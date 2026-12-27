"""Matched M6.6 pixel checks and native-resolution crop strips."""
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


spec = importlib.util.spec_from_file_location('audit_m65', Path(__file__).with_name('audit_m65.py'))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
require, read = audit.require, audit.read


def zones(original, weight):
    # Fixed pixel contrast, independent of tensor, face scale and output.
    y = cv.cvtColor(original[..., :3], cv.COLOR_RGB2GRAY)
    kernel = np.ones((3, 3), np.uint8)
    core = cv.erode(weight, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0) > .35
    span = cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel)
    return {'edge': core & (span >= 16), 'quiet': core & (span <= 5)}


def check_plan(prev, now, support):
    with np.load(prev/'corrections.npz') as old, np.load(now/'corrections.npz') as new:
        base, peak, edge = old['peak'], new['peak'], new['structure']
        require(np.array_equal(new['baseline_peak'], base), 'Baseline was not reproduced')
        require(all(np.array_equal(old[k], new[k]) for k in old.files if k != 'peak'),
                'An unrelated correction changed')
        require(edge.shape == support.shape and np.isfinite(edge).all()
                and edge.min() >= 0 and edge.max() <= 1 and not edge[~support].any(),
                'Invalid structure map')
        require(np.array_equal(peak, base*(1-.8*edge)), 'Unexpected attenuation')
        return base, peak


def strip(path, images, delta):
    # Center the crop on the largest total version difference in a 49 px window.
    score = cv.boxFilter(delta.astype('f'), -1, (49, 49), borderType=cv.BORDER_CONSTANT)
    h, w = delta.shape
    side = min(h, w, 232)
    y, x = np.unravel_index(score.argmax(), score.shape)
    x, y = int(np.clip(x-side//2, 0, w-side)), int(np.clip(y-side//2, 0, h-side))
    crop = np.s_[y:y+side, x:x+side]
    board = Image.new('RGB', (4*side+15, side+30), '#14181e')
    draw = ImageDraw.Draw(board)
    labels = ['Original', 'M6.5.1', 'M6.6', '|Difference| x 32']
    tiles = [Image.fromarray(im[crop][..., :3]) for im in images]
    tiles.append(Image.fromarray(np.minimum(delta[crop]*32, 255).astype('uint8')))
    for i, (label, tile) in enumerate(zip(labels, tiles)):
        left = i*(side+5)
        board.paste(tile, (left, 30))
        draw.text((left+4, 8), label, fill='#e5efff')
    board.save(path)
    return [x, y, side]


def measure(old, work, ref, row, sample):
    name = row['round']
    prev, now = old/name/'result', work/name/'result'
    report = row['report']
    require(all(report[k] == ref['report'][k] for k in
                ('quarter_turn', 'eye_px', 'roi_xyxy', 'patch_xyxy', 'spots')), 'Unmatched face')
    original = audit.decode(now/'original.png')
    require(np.array_equal(original, audit.decode(prev/'original.png')), 'Mismatched original')
    with np.load(Path(sample['evidence']).with_name('guards.npz')) as guards:
        weight = guards['weights']
    x, y, r, b = report['patch_xyxy']
    inside = np.s_[y:b, x:r]
    base, peak = check_plan(prev, now, weight[inside] > 0)
    regions = zones(original, weight)
    result = dict(round=name, source=row['source'], group=row['group'], levels={})
    for level, strength in audit.LEVELS.items():
        before, after = [audit.decode(p/(level+'.png')) for p in (prev, now)]
        a, z = [audit.validate_delta(original, im, weight > 0) for im in (before, after)]
        require(np.array_equal(a[inside], np.rint(base*strength))
                and np.array_equal(z[inside], np.rint(peak*strength))
                and (a*z >= 0).all() and (np.abs(z) <= np.abs(a)).all(),
                'Changed sign, strength or baseline')
        delta = np.abs(z-a)
        stats = dict(changed=int(np.count_nonzero(delta)), max_difference=int(delta.max()),
                     texture_before=ref['metrics'][level]['texture_ratio'],
                     texture_after=row['metrics'][level]['texture_ratio'])
        for key, mask in regions.items():
            stats[key] = dict(n=int(mask.sum()), before=int(np.abs(a[mask]).sum()),
                              after=int(np.abs(z[mask]).sum()))
        result['levels'][level] = stats
        if level == 'balanced':
            result['crop_xy_size'] = strip(work/'crops'/(name+'.png'), (original, before, after), delta)
    return result


def summary(rows, level):
    items = [row['levels'][level] for row in rows]
    data = dict(changed=sum(s['changed'] > 0 for s in items),
                max_difference=max((s['max_difference'] for s in items), default=0))
    for key in ('edge', 'quiet'):
        totals = {field: sum(s[key][field] for s in items) for field in ('n', 'before', 'after')}
        before = totals['before']
        data[key] = dict(**totals, retained=round(totals['after']/before, 5) if before else None)
    for key in ('texture_before', 'texture_after'):
        values = [s[key] for s in items if s[key] is not None]
        data[key] = median(values) if values else None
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
                and ref['report']['version'] == 'M6.5.1' and row['report']['version'] == 'M6.6'
                and ref['report']['chosen'] == row['report']['chosen']
                and all(ref[k] == row[k] for k in ('group', 'source', 'input_sha256', 'state'))
                and entry['sha256'] == sample['sha256'] == digest(Path(sample['evidence'])),
                'Mismatched trial')
        if row['state'] == 'candidate':
            rows.append(measure(old, work, ref, row, sample))
    levels = {level: summary(rows, level) for level in audit.LEVELS}
    data = dict(levels=levels, candidates=len(rows), skipped=len(entries)-len(rows),
                evaluation_sha256=digest(work/'evaluation.json'), rows=rows)
    with (work/'comparison.json').open('x', encoding='utf8') as output:
        json.dump(data, output, indent=2, ensure_ascii=False, allow_nan=False)
    print(levels, flush=True)
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    compare(cz.project.open(parser.parse_args().job))
