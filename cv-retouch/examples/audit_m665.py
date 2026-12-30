"""Independently check native M6.6.5 outputs and create color review panels."""
import argparse
import hashlib
import importlib.util
from pathlib import Path
from statistics import median

import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


spec = importlib.util.spec_from_file_location('batch_m665', Path(__file__).with_name('batch_m665.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
prior = batch.upstream.prior
read, write, require = batch.read, batch.write, batch.require
board = batch.upstream.board


def approved(paths, area, base, original):
    with np.load(paths['guards']) as guards:
        weight, points = guards['weights'], guards['points68']
        locked = np.logical_or.reduce([guards[k] for k in prior.LOCKS])
        require(not weight[locked].any(), 'Broken protection mask')
    prior.validate_delta(original, base, weight > 0)
    rgb = base[area][..., :3]
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    with np.load(paths['plan']) as plan, np.load(paths['relief']) as relief:
        ok = ((weight[area] > 0) & (plan['confidence'] == 0) & (plan['structure'] < .92)
              & (relief['eyes'] == 0) & (relief['folds'] == 0))
    ok &= (base[area][..., 3:] == 255).all(2)
    ok &= (y > 42) & (y < 235) & (rgb.min(2) > 6) & (rgb.max(2) < 249)
    ok &= np.abs(rgb[..., 0].astype('i2')-original[area][..., 0]) <= 8
    axes = rgb[..., :2].astype('f')-rgb[..., 1:]
    core = ok & (weight[area] > .35)
    if core.any():
        ok &= np.linalg.norm(axes-np.median(axes[core], axis=0), axis=2) < 23
    else:
        ok.fill(False)
    kernel = np.ones((3, 3), np.uint8)
    ok = cv.erode(ok.astype('uint8'), kernel, borderType=cv.BORDER_CONSTANT, borderValue=0) > 0
    ok &= cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel) < 25
    return ok, points, axes


def local_residual(axes, ok, d):
    # An independent isotropic neighborhood, frozen before editing. This is
    # descriptive and does not use the detector's peak or opposing samples.
    sigma = float(np.clip(.045*d, 2, 38))
    def blur(a):
        return cv.GaussianBlur(a, (0, 0), sigma, borderType=cv.BORDER_CONSTANT)
    ref = blur(axes*ok[..., None])/np.maximum(blur(ok.astype('f'))[..., None], 1e-6)
    return axes-ref


def check_shift(base, face, original, area, plan, factor, ok, residual):
    require(base.shape == face.shape and np.array_equal(base[..., 3:], face[..., 3:]), 'Alpha changed')
    diff = face[..., :3].astype('i2')-base[..., :3]
    delta = diff[area]
    require(np.count_nonzero(diff) == np.count_nonzero(delta)
            and not delta[~ok].any(), 'Change outside approved skin')
    changed = (delta != 0).any(2)
    rgb = face[area][..., :3][changed]
    total = face[..., :3].astype('i2')-original[..., :3]
    require(np.abs(total).max() <= 14 and np.abs(delta).max() <= 6
            and not ((rgb == 0) | (rgb == 255)).any(), 'Out of range or clipped')
    # Recover actual R-G and G-B reductions from decoded pixels. The luma
    # bound chooses the closest common offset without using the renderer.
    reductions = delta[..., 1:]-delta[..., :2]
    luma = delta.astype('i4') @ np.array([299, 587, 114], 'i4')
    require(np.array_equal(reductions, np.rint(plan*factor))
            and np.abs(luma).max() <= 500, 'Wrong color or luma')
    mask = reductions > 0
    before, after = residual[mask], residual[mask]-reductions[mask]
    def rms(a):
        return round(float(np.sqrt(np.mean(a*a))), 5) if a.size else None
    metrics = dict(changed=int(changed.sum()), red=int(mask[..., 0].sum()),
                   yellow=int(mask[..., 1].sum()), max_step=int(np.abs(delta).max()),
                   total_max=int(np.abs(total).max()), protected_changes=0,
                   luma_max=float(np.abs(luma).max()/1000),
                   luma_mean=round(float(luma[ok].mean()/1000), 6) if ok.any() else None,
                   chroma_before=rms(before), chroma_after=rms(after))
    return metrics, reductions


def panels(work, name, base, variants, points, d, area, reductions):
    h, w = base.shape[:2]
    side = min(h, w, max(160, round(2.8*d)))
    center = .72*points[36:48].mean(0)+.28*points[8]
    x, y = np.clip(np.rint(center-side/2), 0, [w-side, h-side]).astype(int)
    box = np.s_[y:y+side, x:x+side]
    # Use the strong field only when the balanced result is unchanged.
    which = 1 if reductions[1].any() else 2
    field = np.zeros((h, w, 2), 'i2')
    field[area] = reductions[which]
    strength = field.max(2)
    alpha = np.where(strength, .47+.09*strength, 0)[..., None].clip(0, 1)
    gray = cv.cvtColor(base[..., :3], cv.COLOR_RGB2GRAY)[..., None]*.35
    colors = np.where((field[..., 0] >= field[..., 1])[..., None], [255, 98, 104], [255, 215, 55])
    overlay = np.rint(gray*(1-alpha)+colors*alpha).astype('uint8')
    size = min(420, side)
    def tile(im):
        return Image.fromarray(im[box][..., :3]).resize((size, size), Image.Resampling.LANCZOS)
    board(work/'proofs'/(name+'.png'), [tile(base), tile(variants[which]), tile(overlay)],
          ['M6.6.4 / Base', 'Balanced' if which == 1 else 'Strong', 'Red  /  Yellow'])
    k = min(h, w, max(114, min(272, round(.85*d))))
    score = cv.boxFilter(strength.astype('f'), -1, (41, 41), borderType=cv.BORDER_CONSTANT)
    cy, cx = np.unravel_index(score.argmax(), score.shape)
    left, top = max(0, min(w-k, int(cx)-k//2)), max(0, min(h-k, int(cy)-k//2))
    crop = np.s_[top:top+k, left:left+k]
    board(work/'crops'/(name+'.png'), [Image.fromarray(a[crop][..., :3]) for a in (base, *variants)],
          ['Base', 'Light', 'Balanced', 'Strong'])
    return dict(level=('balanced' if which == 1 else 'strong'), face=[int(x), int(y), side],
                native=[left, top, k])


def verify(work, rec, expected, worker):
    name, item, doc, native = expected
    folder = work/rec['folder']
    ticket = work/('ticket-'+name+'.json')
    require(name == rec['round'] and folder.resolve().parent == work
            and digest(ticket) == rec['ticket'] and read(ticket) == doc, 'Mismatched trial')
    task = read(folder/'round.json')
    require(task['args'] == [str(ticket), rec['ticket']]
            and worker == task['script_sha256'] == digest(folder/'task.py')
            and task['source'] == item['source'] and task['input_sha256'] == doc['input_sha256']
            == digest(Path(item['source'])), 'Changed source or worker')
    paths = {k: Path(v['path']) for k, v in doc['files'].items()}
    require(all(digest(p) == doc['files'][k]['sha256'] for k, p in paths.items()), 'Changed inputs')
    result = folder/'result'
    report = read(result/'report.json')
    require(rec['report'] == digest(result/'report.json') and report['version'] == 'M6.6.5'
            and report['subject'] == doc['subject'] and report['round'] == name
            and report['plan_hash'] == digest(result/'color.npz')
            and report['baseline_hash'] == doc['baseline_hash'], 'Changed report or color plan')
    ref = read(paths['report'])
    x, y, r, b = ref['roi_xyxy']
    u, v, right, bottom = ref['patch_xyxy']
    area = np.s_[v:bottom, u:right]
    turn, d = ref['quarter_turn'], ref['eye_px']
    before = prior.decode(native)
    require(hashlib.sha256(before).hexdigest() == doc['baseline_hash'], 'Wrong M6.6.4 pixels')
    base = np.rot90(before[y:b, x:r], turn).copy()
    original = prior.decode(paths['original'])
    ok, points, axes = approved(paths, area, base, original)
    residual = local_residual(axes, ok, d)
    with np.load(result/'color.npz') as data:
        plan = data['plan']
    require(plan.shape == axes.shape and np.isfinite(plan).all() and (plan >= 0).all()
            and (plan <= (6, 4)).all() and not plan[~ok].any(), 'Invalid color plan')
    variants, reductions, levels = [], [], {}
    for level, factor in prior.LEVELS.items():
        path = result/('portrait_'+level+'.png')
        entry = report['levels'][level]
        require(path.exists() == bool(entry['changed']), 'Missing or redundant PNG')
        image = prior.decode(path) if path.exists() else before
        require(image.shape == before.shape and hashlib.sha256(image).hexdigest() == entry['pixel_hash'],
                'Native output changed')
        for section in (np.s_[:y], np.s_[b:], np.s_[y:b, :x], np.s_[y:b, r:]):
            require(np.array_equal(image[section], before[section]), 'Outside ROI changed')
        face = np.rot90(image[y:b, x:r], turn).copy()
        stats, actual = check_shift(base, face, original, area, plan, factor, ok, residual)
        if stats['changed']:
            _, _, sizes, _ = cv.connectedComponentsWithStats(actual.any(2).astype('uint8'))
            require(sizes[1:, cv.CC_STAT_AREA].min() >= max(6, round(.00008*d*d)),
                    'Isolated pixels in quantized render')
        require(stats['changed'] == entry['changed'] and (not reductions or
                (actual >= reductions[-1]).all()), 'Changed count or strength order')
        levels[level] = stats
        variants.append(face)
        reductions.append(actual)
    record = dict(round=name, folder=folder.name, subject=doc['subject'], source=Path(item['source']).name,
                  color=report['color'], levels=levels)
    if reductions[-1].any():
        record['proof'] = panels(work, name, base, variants, points, d, area, reductions)
    print(name, levels['balanced']['changed'], flush=True)
    return record


def summarize(rows, level):
    items = [r['levels'][level] for r in rows]
    ratios = [x['chroma_after']/x['chroma_before'] for x in items if x['chroma_before']]
    result = {k: sum(x[k] for x in items) for k in ('changed', 'red', 'yellow', 'protected_changes')}
    for key in ('max_step', 'total_max', 'luma_max'):
        result[key] = max((x[key] for x in items), default=0)
    result.update(outputs=sum(x['changed'] > 0 for x in items),
                  improved=sum(r < 1 for r in ratios),
                  median_ratio=round(median(ratios), 5) if ratios else None)
    return result


def audit(job):
    cv.setNumThreads(2)
    work = job/'work'
    trial = read(work/'trials.json')
    previous = cz.project.open(Path(trial['previous']))
    records, skipped = batch.inputs(previous)
    require(trial['version'] == 'M6.6.5' and skipped == trial['skipped']
            and trial['worker'] == digest(work/'color.py')
            and trial['evaluation'] == digest(previous/'work/evaluation.json'), 'Changed trial')
    for name in ('proofs', 'crops'):
        (work/name).mkdir()
    rows = [verify(work, rec, expected, trial['worker'])
            for rec, expected in zip(trial['records'], records, strict=True)]
    levels = {level: summarize(rows, level) for level in prior.LEVELS}
    summary = dict(scanned=len(rows), skipped=skipped, replay=trial['replay'], levels=levels)
    write(work/'evaluation.json', dict(ok=True, summary=summary, rows=rows))
    print(summary, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    audit(cz.project.open(parser.parse_args().job))
