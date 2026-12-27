"""Audit M6.6.1 against the protected and pre-protection plans at matched strengths."""
import argparse
import importlib.util
import json
from pathlib import Path
from statistics import median

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw
import changzhao as cz
from changzhao.run import digest


spec = importlib.util.spec_from_file_location('compare_m66', Path(__file__).with_name('compare_m66.py'))
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
audit, require, read = prior.audit, prior.require, prior.read


def strip(path, images, delta):
    # Preserve native pixels and a margin of context around the largest change.
    score = cv.boxFilter(delta.astype('f'), -1, (49, 49), borderType=cv.BORDER_CONSTANT)
    h, w = delta.shape
    side = min(h, w, 260)
    cy, cx = np.unravel_index(score.argmax(), score.shape) if delta.any() else (h//2, w//2)
    x, y = int(np.clip(cx-side//2, 0, w-side)), int(np.clip(cy-side//2, 0, h-side))
    crop = np.s_[y:y+side, x:x+side]
    board = Image.new('RGB', (4*side+15, side+30), '#14181e')
    draw = ImageDraw.Draw(board)
    tiles = [Image.fromarray(im[crop][..., :3]) for im in images]
    tiles.append(Image.fromarray(np.minimum(delta[crop]*64, 255).astype('uint8')))
    for i, (label, tile) in enumerate(zip(('Original', 'M6.6', 'M6.6.1', 'Difference x64'), tiles)):
        left = i*(side+5)
        board.paste(tile, (left, 30))
        draw.text((left+4, 8), label, fill='#e5efff')
    board.save(path)
    return [x, y, side]


def check_plan(prev, now, w, d):
    with np.load(prev/'corrections.npz') as old, np.load(now/'corrections.npz') as new:
        base, prior_peak, peak = old['baseline_peak'], old['peak'], new['peak']
        require(all(np.array_equal(old[k], new[k]) for k in old.files if k != 'peak')
                and np.array_equal(prior_peak, new['protected_peak'])
                and np.array_equal(prior_peak, base*(1-.8*old['structure'])), 'Baseline changed')
        change = peak-prior_peak
        require(np.array_equal(change, new['recovery']) and np.isfinite(change).all()
                and change.min() >= 0 and change.max() <= 2.50001
                and np.all(peak <= np.maximum(prior_peak, base))
                and np.all(prior_peak*base >= 0) and np.all(np.abs(prior_peak) <= np.abs(base))
                and not change[(w <= 0) | (old['confidence'] > 0)].any()
                and (d < 160 or not change.any()), 'Invalid recovery')
        return base, prior_peak, peak


def measure(old, work, ref, row, sample):
    name = row['round']
    prev, now = old/name/'result', work/name/'result'
    report = row['report']
    require(all(report[k] == ref['report'][k] for k in
                ('quarter_turn', 'eye_px', 'roi_xyxy', 'patch_xyxy', 'structure', 'spots')),
            'Face or spot decision changed')
    original = audit.decode(now/'original.png')
    require(np.array_equal(original, audit.decode(prev/'original.png')), 'Mismatched original')
    evidence = Path(sample['evidence'])
    with np.load(evidence.with_name('guards.npz')) as guards:
        w = guards['weights']
    x, y, r, b = report['patch_xyxy']
    inside = np.s_[y:b, x:r]
    d = report['eye_px']
    base, protected, peak = check_plan(prev, now, w[inside], d)
    regions = prior.zones(original, w)
    result = dict(round=name, source=row['source'], subject=report['chosen'], eye_px=d,
                  detail_scale=report['recovery']['detail_scale'], levels={})
    quiet = regions['quiet'][inside]
    for level, strength in audit.LEVELS.items():
        before, after = [audit.decode(p/(level+'.png')) for p in (prev, now)]
        a, z = [audit.validate_delta(original, im, w > 0) for im in (before, after)]
        raw = np.rint(base*strength)
        require(np.array_equal(a[inside], np.rint(protected*strength))
                and np.array_equal(z[inside], np.rint(peak*strength))
                and (z >= a).all() and (np.abs(z[inside]) <= np.abs(raw)).all()
                and (z[inside]*raw >= 0).all(), 'Rendered shift outside bounds')
        delta = z-a
        require(not delta[regions['edge']].any(), 'High contrast pixels changed')
        stats = dict(changed=int(np.count_nonzero(delta)), max_difference=int(delta.max()),
                     texture_before=ref['metrics'][level]['texture_ratio'],
                     texture_after=row['metrics'][level]['texture_ratio'])
        if stats['texture_before'] is not None:
            require(stats['texture_after'] <= max(1., stats['texture_before']) + .00003,
                    'Fine detail exceeded the guard')
        for key, mask in regions.items():
            stats[key] = dict(n=int(mask.sum()), before=int(np.abs(a[mask]).sum()),
                              after=int(np.abs(z[mask]).sum()))
        stats['quiet_base'] = int(np.abs(raw[quiet]).sum())
        result['levels'][level] = stats
        if level == 'balanced':
            result['crop_xy_size'] = strip(work/'crops'/(name+'.png'), (original, before, after), delta)
    return result


def summary(rows, level):
    data = prior.summary(rows, level)
    items = [r['levels'][level] for r in rows]
    quiet = data['quiet']
    quiet['base'] = sum(v['quiet_base'] for v in items)
    del quiet['retained']
    for key in ('before', 'after'):
        ratios = [v['quiet'][key]/v['quiet_base'] for v in items if v['quiet_base']]
        quiet[key+'_pooled'] = quiet[key]/quiet['base'] if quiet['base'] else None
        quiet[key+'_median'] = median(ratios) if ratios else None
    return data


def compare(job):
    work = job/'work'
    cohort = read(work/'cohort.json')
    old = cz.project.open(Path(cohort['previous']))/'work'
    require(digest(old/'evaluation.json') == cohort['previous_sha256'], 'Previous audit changed')
    previous, verified = [read(root/'evaluation.json') for root in (old, work)]
    require(previous['ok'] and verified['ok'] and
            verified['summary']['worker'] == cohort['script_sha256'] == digest(work/'skin.py'),
            'Missing audit or changed worker')
    (work/'crops').mkdir()
    rows = []
    entries = read(old/'cohort.json')['samples']
    pairs = zip(previous['rows'], verified['rows'], entries, cohort['samples'], strict=True)
    for i, (ref, row, entry, sample) in enumerate(pairs, 1):
        require(ref['round'] == row['round'] == f'{i:03d}-skin{i}'
                and ref['report']['version'] == 'M6.6' and row['report']['version'] == 'M6.6.1'
                and ref['report']['chosen'] == row['report']['chosen']
                and all(ref[k] == row[k] for k in ('group', 'source', 'input_sha256', 'state'))
                and entry['sha256'] == sample['sha256'] == digest(Path(sample['evidence'])),
                'Mismatched trial')
        if row['state'] == 'candidate':
            rows.append(measure(old, work, ref, row, sample))
    small = [r for r in rows if r['eye_px'] < 100]
    data = dict(candidates=len(rows), small_faces=len(small), skipped=len(entries)-len(rows),
                all_levels={k: summary(rows, k) for k in audit.LEVELS},
                small_levels={k: summary(small, k) for k in audit.LEVELS},
                evaluation_sha256=digest(work/'evaluation.json'), rows=rows)
    with (work/'comparison.json').open('x', encoding='utf8') as output:
        json.dump(data, output, indent=2, ensure_ascii=False, allow_nan=False)
    print(data['small_levels']['balanced'], flush=True)
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    compare(cz.project.open(parser.parse_args().job))
