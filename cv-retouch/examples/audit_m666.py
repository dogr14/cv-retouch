"""Decode full M6.6.6 renders, verify actual changes and prepare photographic reviews."""
import argparse
from collections import Counter
import hashlib
import importlib.util
from pathlib import Path
from statistics import median

import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


spec = importlib.util.spec_from_file_location('batch_m666', Path(__file__).with_name('batch_m666.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
model = batch.module('finish_m666')
prior = batch.upstream.prior
read, write, require = batch.read, batch.write, batch.require
board = batch.upstream.board


def panels(work, name, base, variants, area, p, d, neck, core, match):
    h, w = base.shape[:2]
    focus = .60*p[36:48].mean(0)+.40*p[8]
    side = min(w, h, max(164, round(2.94*d)))
    x, y = np.clip(np.rint(focus-side/2), 0, [w-side, h-side]).astype(int)
    size = min(410, side)
    def tile(a):
        im = Image.fromarray(a[y:y+side, x:x+side, :3])
        return im.resize((size, size), Image.Resampling.LANCZOS)
    board(work/'proofs'/(name+'.png'), [tile(a) for a in (base, *variants)],
          ['M6.6.5 / Base', 'Light', 'Balanced', 'Editorial'])
    # Keep the selected neck samples and the chin in view, including rolled portraits.
    overlay = base[..., :3].astype('f')*.55
    mask = np.zeros(overlay.shape[:2], bool)
    mask[area] = core
    overlay[mask] += [22, 100, 88]
    overlay[neck] += [112, 73, 15]
    side = min(h, w, max(140, round(2.25*d)))
    x, y = np.clip(np.rint(p[8]-side/2), 0, [w-side, h-side]).astype(int)
    size = min(400, side)
    board(work/'references'/(name+'.png'), [tile(base), tile(overlay.clip(0, 255).astype('uint8'))],
          ['Base / Chin', 'Face + neck' if match else 'No color match'])
    diff = np.abs(variants[-1][..., :3].astype('i2')-base[..., :3]).max(2)
    side = size = min(h, w, max(136, min(250, round(d))))
    energy = cv.boxFilter(diff.astype('f'), -1, (47, 47), borderType=cv.BORDER_CONSTANT)
    iy, ix = np.unravel_index(energy.argmax(), energy.shape)
    x, y = np.clip([ix-side//2, iy-side//2], 0, [w-side, h-side]).astype(int)
    board(work/'crops'/(name+'.png'), [tile(a) for a in (base, *variants)],
          ['Base', 'Light', 'Balanced', 'Editorial'])


def check_pixels(base, face, original, area, plan, support, strength, last):
    require(face.shape == base.shape and np.array_equal(face[..., 3:], base[..., 3:]), 'Alpha changed')
    delta = face[..., :3].astype('i2')-base[..., :3]
    local = delta[area]
    require(np.count_nonzero(delta) == np.count_nonzero(local) and not local[support <= 0].any(),
            'Outside approved skin')
    changed = local.any(2)
    total = face[..., :3].astype('i2')-original[..., :3]
    require(delta.min() >= 0 and delta.max() <= 13 and np.abs(total).max() <= 14
            and not (face[area][..., :3][changed] == 255).any(), 'Clipping or excessive change')
    chroma = local[..., :2]-local[..., 1:]
    luma = local.astype('i4') @ np.array([299, 587, 114], 'i4')/1000.
    quantized = np.rint(plan*strength)
    require(np.array_equal(chroma, quantized[..., 1:]) and
            np.abs(luma-quantized[..., 0]).max() <= .50001, 'Wrong luma or chroma')
    require((np.abs(quantized) >= np.abs(last)).all() and (last*quantized >= 0).all(),
            'Out-of-order adjustments')
    core = support > .35
    stats = dict(changed=int(changed.sum()), tinted=int(chroma.any(2).sum()),
                 max_step=int(delta.max()), total_max=int(np.abs(total).max()),
                 mean_lift=round(float(luma[core].mean()), 4) if core.any() else 0.,
                 protected_changes=0)
    return stats, quantized


def gap_after(rgb, matched, reference):
    px = rgb[matched, :3].astype('f')
    return round(float(np.linalg.norm(np.median(px[:, :2]-px[:, 1:], 0)-reference)), 4)


def verify(work, trial, rec, row):
    result, report = batch.check_round(work, trial, rec, row, 'finish.npz')
    name, item, doc, native = row
    paths = {k: Path(v['path']) for k, v in doc['files'].items()}
    ref = read(paths['report'])
    x, y, r, b = ref['roi_xyxy']
    u, v, right, bottom = ref['patch_xyxy']
    area = np.s_[v:bottom, u:right]
    turn, d = ref['quarter_turn'], ref['eye_px']
    before = prior.decode(native)
    require(hashlib.sha256(before).hexdigest() == doc['baseline_hash'], 'Changed native baseline')
    base = np.rot90(before[y:b, x:r], turn).copy()
    original = prior.decode(paths['original'])
    with np.load(paths['guards']) as guards:
        w, other, p = guards['weights'], guards['other_faces'], guards['points68']
        locks = np.logical_or.reduce([guards[k] for k in prior.LOCKS])
        require(not w[locks].any() and not (base[locks] != original[locks]).any(), 'Broken hard lock')
    with np.load(paths['relief']) as rel, np.load(paths['plan']) as pr:
        reserved = (rel['eyes'] > 0) | (rel['folds'] > 0)
        light, support, prev = model.skin666(original[area], base[area], w[area],
                                             pr['structure'], pr['confidence'], reserved)
    with np.load(result/'finish.npz') as pack:
        plan, neck, target = pack['plan'], pack['neck'], pack['target']
    require(neck.dtype == bool and neck.shape == other.shape and not neck[other].any()
            and not neck[w > 0].any() and not neck[~model.neck_zone666(other.shape, p, d)].any()
            and (original[neck, 3:] == 255).all(), 'Invalid neck reference')
    core = support > .35
    info = report['neck']
    if trial['light_only']:
        require(not neck.any() and not target.any() and info['reason'] == 'disabled', 'Unexpected tint')
    else:
        expected, check = model.neck_match666(base[area][core], original[neck], d)
        require(np.array_equal(expected, target) and info == check, 'Different neck samples')
    require(plan.shape == (*support.shape, 3) and np.isfinite(plan).all()
            and (plan[..., 0] >= 0).all() and (plan[..., 0] <= 10.001).all()
            and not plan[(support <= 0) | reserved].any()
            and (np.abs(plan[..., 1:]) <= np.abs(target)+1e-5).all()
            and (plan[..., 1:]*target >= 0).all(), 'Invalid finish plan')
    if target.any():
        center = info['band_center']
        matched = core & (np.abs(light-center) <= 12)
        sample = original[neck, :3].astype('f')
        sample = sample[np.abs(cv.transform(sample[:, None, :],
                        np.array([[.299, .587, .114]], 'f')).ravel()-center) <= 12]
        reference = np.median(sample[:, :2]-sample[:, 1:], 0)
        info['gap_before'] = gap_after(base[area], matched, reference)
    texture = model.fine666(light, support, d)
    last = np.zeros_like(plan)
    variants, levels = [], {}
    for level, factor in model.LEVELS666.items():
        entry = report['levels'][level]
        path = result/('portrait_'+level+'.png')
        require(path.exists() == bool(entry['changed']), 'Missing or redundant render')
        current = prior.decode(path) if path.exists() else before
        require(before.shape == current.shape and hashlib.sha256(current).hexdigest() == entry['pixel_hash'],
                'Changed PNG')
        for part in (np.s_[:y], np.s_[b:], np.s_[y:b, :x], np.s_[y:b, r:]):
            require(np.array_equal(before[part], current[part]), 'Outside portrait changed')
        face = np.rot90(current[y:b, x:r], turn).copy()
        require(np.array_equal(base[neck | locks], face[neck | locks]), 'Reference or hard lock changed')
        stats, last = check_pixels(base, face, original, area, plan, support, factor, last)
        require(stats['changed'] == entry['changed'], 'Wrong change count')
        after = cv.cvtColor(face[area][..., :3].astype('f'), cv.COLOR_RGB2GRAY)
        fine = model.fine666(after, support, d)
        tolerance = max(.07, .08*texture)
        require(texture-tolerance-1e-4 <= fine <= max(.16, texture+tolerance)+1e-4,
                'Excess fine texture change')
        stats['fine_change'] = round(fine-texture, 5)
        if target.any():
            stats['gap_after'] = gap_after(face[area], matched, reference)
        variants.append(face)
        levels[level] = stats
    panels(work, name, base, variants, area, p, d, neck, core, bool(target.any()))
    print(name, info['reason'], levels['editorial']['mean_lift'], flush=True)
    return dict(round=name, subject=doc['subject'], source=Path(item['source']).name, folder=rec['folder'],
                neck=info, light=report['light'], levels=levels)


def audit(job):
    cv.setNumThreads(1)
    work = job/'work'
    trial = read(work/'trials.json')
    previous = cz.project.open(Path(trial['previous']))
    records, skipped = batch.inputs(previous, trial['light_only'])
    require(trial['version'] == 'M6.6.6' and trial['worker'] == digest(work/'finish.py')
            and trial['evaluation'] == digest(previous/'work/evaluation.json')
            and skipped == trial['skipped'], 'Changed trial')
    for name in ('proofs', 'references', 'crops'):
        (work/name).mkdir()
    rows = [verify(work, trial, rec, item) for rec, item in zip(trial['records'], records, strict=True)]
    summary = dict(scanned=len(rows), skipped=skipped, replay=trial['replay'],
                   neck=dict(Counter(row['neck']['reason'] for row in rows)), levels={})
    for level in model.LEVELS666:
        items = [row['levels'][level] for row in rows]
        summary['levels'][level] = dict(outputs=sum(i['changed'] > 0 for i in items),
            tinted=sum(i['tinted'] > 0 for i in items), changed=sum(i['changed'] for i in items),
            max_step=max((i['max_step'] for i in items), default=0),
            total_max=max((i['total_max'] for i in items), default=0),
            median_lift=median(i['mean_lift'] for i in items) if items else None,
            protected_changes=sum(i['protected_changes'] for i in items))
    write(work/'evaluation.json', dict(ok=True, summary=summary, rows=rows))
    print(summary, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    audit(cz.project.open(parser.parse_args().job))
