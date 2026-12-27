"""Decode and audit M6.6.4. Build matched face-scale comparisons from PNG pixels."""
import argparse
import hashlib
import importlib.util
from pathlib import Path
from statistics import median

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import changzhao as cz
from changzhao.run import digest


spec = importlib.util.spec_from_file_location('batch_m664', Path(__file__).with_name('batch_m664.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
prev = batch.prior.module('audit_m663')
prior = prev.prior
read, write, require = batch.read, batch.write, batch.require


def board(path, tiles, labels):
    side = tiles[0].width
    canvas = Image.new('RGB', ((side+5)*len(tiles)-5, side+36), '#151923')
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=14 if side > 240 else 11)
    for i, (tile, label) in enumerate(zip(tiles, labels, strict=True)):
        x = (side+5)*i
        canvas.paste(tile, (x, 36))
        draw.text((x+8, 10), label, font=font, fill='#eff1f7')
    canvas.save(path)


def proofs(work, name, face, variants, points, d):
    # Keep the head in the same position in all columns. Do not upscale.
    h, w = face.shape[:2]
    side = min(w, h, max(160, round(2.85*d)))
    center = .72*points[36:48].mean(0)+.28*points[8]
    x, y = np.clip(np.rint(center-side/2), 0, [w-side, h-side]).astype(int)
    box = np.s_[y:y+side, x:x+side]
    size = min(side, 420)
    resize = lambda im: im.resize((size, size), Image.Resampling.LANCZOS)
    images = [resize(Image.fromarray(a[box][..., :3])) for a in (face, *variants)]
    signed = variants[1][box][..., 0].astype('i2')-face[box][..., 0]
    gray = cv.cvtColor(face[box][..., :3], cv.COLOR_RGB2GRAY).astype('f')*.29
    color = np.where((signed > 0)[..., None], [255, 176, 74], [57, 193, 255])
    opacity = np.where(signed == 0, 0, .32+.68*np.minimum(np.abs(signed)/6, 1))[..., None]
    overlay = np.rint(gray[..., None]*(1-opacity)+color*opacity).astype('uint8')
    board(work/'proofs'/(name+'.png'), [images[0], images[2], resize(Image.fromarray(overlay))],
          ['M6.6.3  /  Base', 'M6.6.4  /  Balanced', 'Dodge +   /   Burn -'])
    board(work/'strengths'/(name+'.png'), images, ['Base', 'Light', 'Balanced', 'Strong'])
    return dict(box=[int(x), int(y), side], display=size)


def check_inputs(work, rec, expected, worker):
    name, item, doc, native = expected
    require(rec['round'] == name and (work/rec['folder']).resolve().parent == work,
            'Mismatched trial path')
    folder = work/rec['folder']
    manifest = read(folder/'round.json')
    ticket = work/('ticket-'+name+'.json')
    require(rec['ticket'] == digest(ticket) and read(ticket) == doc
            and manifest['args'] == [str(ticket), rec['ticket']]
            and manifest['script_sha256'] == worker == digest(folder/'task.py')
            and manifest['source'] == item['source'] and digest(Path(item['source'])) ==
            manifest['input_sha256'] == doc['input_sha256'], 'Changed round or source')
    paths = {k: Path(v['path']) for k, v in doc['files'].items()}
    require(all(digest(p) == doc['files'][k]['sha256'] for k, p in paths.items()),
            'Changed evidence')
    result = folder/'result'
    report = read(result/'report.json')
    require(report['version'] == 'M6.6.4' and report['round'] == name
            and report['subject'] == doc['subject'] and report['baseline_hash'] == doc['baseline_hash'],
            'Wrong subject or baseline')
    return result, report, paths


def check_plan(paths, result, ref, original, baseline):
    u, v, right, bottom = ref['patch_xyxy']
    area = np.s_[v:bottom, u:right]
    with np.load(paths['guards']) as pack:
        w = pack['weights']
        points = pack['points68']
        locks = np.logical_or.reduce([pack[k] for k in prior.LOCKS])
        require(not w[locks].any() and w.shape == original.shape[:2], 'Broken hard lock')
    with np.load(paths['plan']) as plan, np.load(paths['relief']) as relief:
        keep = (relief['eyes'] > 0) | (relief['folds'] > 0) | (plan['confidence'] > 0)
        skin = (w[area] > 0) & ~keep & np.all(baseline[area][..., 3:] == 255, axis=2)
        allowed = skin & (plan['structure'] < .98)
    with np.load(result/'sculpt.npz') as pack:
        delta, zones = pack['delta'], pack['regions']
    y, cr, cb = cv.split(cv.cvtColor(original[area][..., :3], cv.COLOR_RGB2YCrCb))
    kernel = np.ones((3, 3), np.uint8)
    allowed &= cv.erode(skin.astype('uint8'), kernel, borderType=cv.BORDER_CONSTANT, borderValue=0) > 0
    allowed &= (y > 36) & (y < 239) & (cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel) < 23)
    core = skin & (w[area] > .35)
    if core.any():
        allowed &= np.hypot(cr-np.median(cr[core]), cb-np.median(cb[core])) < 15
    else:
        allowed.fill(False)
    require(delta.shape == zones.shape == skin.shape and np.isfinite(delta).all()
            and np.max(np.abs(delta)) <= 8 and not delta[~allowed].any()
            and not delta[zones == 0].any() and np.isin(zones, (0, 1, 2, 3)).all(),
            'Sculpt plan outside permitted skin')
    permit = np.zeros_like(locks)
    permit[area] = allowed
    return w, points, delta, zones, permit, core, w[area]*skin


def verify(work, rec, expected, worker):
    name, item, doc, native = expected
    result, report, paths = check_inputs(work, rec, expected, worker)
    ref = read(paths['report'])
    x, y, r, b = ref['roi_xyxy']
    turn, d = ref['quarter_turn'], ref['eye_px']
    u, v, right, bottom = ref['patch_xyxy']
    area = np.s_[v:bottom, u:right]
    before = prior.decode(native)
    require(hashlib.sha256(before).hexdigest() == doc['baseline_hash'], 'Wrong native baseline')
    baseline = np.rot90(before[y:b, x:r], turn).copy()
    original = prior.decode(paths['original'])
    w, points, plan, zones, permit, core, skin = check_plan(paths, result, ref, original, baseline)
    prior.validate_delta(original, baseline, w > 0)
    tex0 = prev.texture(baseline[area], skin, d, core)
    for axis in (0, 1):
        require((np.abs(np.diff(plan, axis=axis)) <= np.clip(68./d, .22, .9)+1e-5).all(),
                'Abrupt transition in correction')
    variants, levels = [], {}
    last = np.zeros_like(plan)
    for level, factor in prior.LEVELS.items():
        path = result/('portrait_'+level+'.png')
        shift = np.rint(plan*factor).astype('i2')
        require((last*shift >= 0).all() and (np.abs(shift) >= np.abs(last)).all(),
                'Nonmonotonic signed levels')
        last = shift
        require(path.exists() == bool(shift.any()), 'Missing output or duplicate baseline')
        image = prior.decode(path) if shift.any() else before
        require(image.shape == before.shape and hashlib.sha256(image).hexdigest() ==
                report['levels'][level]['pixel_hash'], 'Native render changed')
        face = np.rot90(image[y:b, x:r], turn).copy()
        if shift.any():
            for section in (np.s_[:y], np.s_[b:], np.s_[y:b, :x], np.s_[y:b, r:]):
                require(np.array_equal(image[section], before[section]), 'Outside crop changed')
        total = prior.validate_delta(original, face, w > 0)
        actual = prior.validate_delta(baseline, face, permit)
        require(np.array_equal(actual[area], shift), 'Rendered shift differs from plan')
        dodge, burn = int((actual > 0).sum()), int((actual < 0).sum())
        require(dodge == report['levels'][level]['dodge'] and burn == report['levels'][level]['burn'],
                'Dodge and burn counts differ')
        tex = prev.texture(face[area], skin, d, core)
        require(tex <= max(.18, 1.05*tex0)+1e-4, 'Excess fine detail')
        counts = {k: int(np.count_nonzero(shift[zones == i])) for i, k in
                  enumerate(('forehead', 'cheek', 'chin'), 1)}
        levels[level] = dict(dodge=dodge, burn=burn, changed=dodge+burn, regions=counts,
                             core_shift=round(float(shift[core].mean()), 5) if core.any() else None,
                             texture_ratio=round(tex/tex0, 5) if tex0 > .05 else None,
                             max_step=int(np.abs(shift).max()), total_max=int(np.abs(total).max()),
                             protected_changes=0)
        variants.append(face)
    record = dict(round=name, source=Path(item['source']).name, folder=rec['folder'],
                  subject=doc['subject'], lighting=report['lighting'], levels=levels)
    if last.any():
        record['proof'] = proofs(work, name, baseline, variants, points, d)
    print(name, levels['balanced']['dodge'], levels['balanced']['burn'], flush=True)
    return record


def summarize(rows, level):
    items = [row['levels'][level] for row in rows]
    shifts = [abs(s['core_shift']) for s in items if s['core_shift'] is not None]
    ratios = [s['texture_ratio'] for s in items if s['texture_ratio'] is not None]
    return dict(outputs=sum(s['changed'] > 0 for s in items),
                both=sum(bool(s['dodge'] and s['burn']) for s in items),
                dodge=sum(s['dodge'] for s in items), burn=sum(s['burn'] for s in items),
                faces={k: sum(s['regions'][k] > 0 for s in items) for k in ('forehead', 'cheek', 'chin')},
                max_step=max((s['max_step'] for s in items), default=0),
                total_max=max((s['total_max'] for s in items), default=0),
                max_abs_mean_shift=max(shifts, default=None),
                texture_median=median(ratios) if ratios else None)


def audit(job):
    cv.setNumThreads(2)
    work = job/'work'
    trial = read(work/'trials.json')
    records, skipped = batch.inputs(cz.project.open(Path(trial['previous'])))
    require(trial['version'] == 'M6.6.4' and digest(work/'sculpt.py') == trial['worker']
            and skipped == trial['skipped'], 'Invalid sculpt trial')
    for name in ('proofs', 'strengths'):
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
