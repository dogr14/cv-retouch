"""Verify native pixels against the fixed M6.6.1 balanced portrait."""
import argparse
import hashlib
import importlib.util
from pathlib import Path
from statistics import median

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw
import changzhao as cz
from changzhao.run import digest


spec = importlib.util.spec_from_file_location('batch_m663', Path(__file__).with_name('batch_m663.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
model = batch.module('relief_m663')
read, write, require = batch.read, batch.write, batch.require
prior = batch.prior.helpers.audit


def crop_strip(path, baseline, candidates, diff):
    # All photo columns use 1:1 pixels. Only the final change mask is amplified.
    h, w = diff.shape
    side = min(240, h, w)
    score = cv.boxFilter(diff.astype('f'), -1, (61, 61), borderType=cv.BORDER_CONSTANT)
    y, x = np.unravel_index(score.argmax(), score.shape)
    left = int(np.clip(x-side//2, 0, w-side))
    top = int(np.clip(y-side//2, 0, h-side))
    area = np.s_[top:top+side, left:left+side]
    canvas = Image.new('RGB', (5*side+16, side+29), '#14181e')
    pen = ImageDraw.Draw(canvas)
    tiles = [Image.fromarray(im[area][..., :3]) for im in [baseline, *candidates]]
    tiles.append(Image.fromarray(np.minimum(255, diff[area]*36).astype('uint8')))
    labels = ('M6.6.1', 'Light', 'Balanced', 'Strong', 'Strong lift x36')
    for i, (tile, label) in enumerate(zip(tiles, labels)):
        offset = i*(side+4)
        canvas.paste(tile, (offset, 29))
        pen.text((offset+4, 8), label, fill='#edf2fc')
    canvas.save(path)
    return [left, top, side]


def texture(image, weight, d, region):
    y = cv.cvtColor(image[..., :3].astype('f'), cv.COLOR_RGB2GRAY)
    sigma = float(np.clip(.004*d, .65, 2.5))
    mean = cv.GaussianBlur(y*weight, (0, 0), sigma)/np.maximum(
        cv.GaussianBlur(weight, (0, 0), sigma), 1e-6)
    return float(np.sqrt(np.mean((y[region]-mean[region])**2))) if region.any() else 0.


def verify(work, source, trial, rec, row, sample):
    name = row['round']
    root = source/'work'/name/'result'
    folder = work/rec['folder']
    ticket = work/('ticket-'+name+'.json')
    task, data = read(folder/'round.json'), read(ticket)
    result = folder/'result'
    report = read(result/'report.json')
    require(digest(ticket) == rec['ticket'] and task['args'] == [str(ticket), rec['ticket']]
            and task['script_sha256'] == trial['worker'] == digest(folder/'task.py')
            and task['input_sha256'] == data['input_sha256'] == sample['input_sha256']
            and task['source'] == sample['source'] and digest(Path(sample['source'])) == task['input_sha256']
            and rec['round'] == data['round'] == report['round'] == name
            and data['subject'] == report['subject'] == sample['subject']
            and data['region'] == report['region'] == trial['region'], 'Trial identity changed')
    paths = {k: root/(k+'.png') for k in ('original', 'balanced')}
    paths.update(report=root/'report.json', plan=root/'corrections.npz',
                 guards=Path(sample['evidence']).with_name('guards.npz'))
    require(all(data['files'][k] == dict(path=str(p), sha256=digest(p))
                for k, p in paths.items()), 'Changed source evidence')
    ref = row['report']
    require(read(paths['report']) == ref, 'Wrong baseline report')
    x, y, r, b = ref['roi_xyxy']
    u, v, right, bottom = ref['patch_xyxy']
    turn, d = ref['quarter_turn'], ref['eye_px']
    area = np.s_[v:bottom, u:right]
    original = prior.decode(paths['original'])
    base = prior.decode(paths['balanced'])
    native = prior.decode(root/'portrait_balanced.png')
    require(hashlib.sha256(native).hexdigest() == ref['levels']['balanced']['pixel_hash']
            and np.array_equal(np.rot90(native[y:b, x:r], turn), base), 'Wrong balanced portrait')
    with np.load(paths['guards']) as pack:
        weights = pack['weights']
        blocked = np.logical_or.reduce([pack[k] for k in prior.LOCKS])
        points = pack['points68']-[u, v]
    require(not weights[blocked].any(), 'Hard lock overlaps skin')
    with np.load(paths['plan']) as plan:
        confidence, structure = plan['confidence'], plan['structure']
    w = weights[area]
    skin = (w > 0) & (confidence == 0)
    eyes, folds = model.guides(points, d, skin)
    if trial['region'] == 'eyes':
        folds.fill(0)
    elif trial['region'] == 'folds':
        eyes.fill(0)
    with np.load(result/'relief.npz') as pack:
        lift = pack['lift']
        require(np.array_equal(eyes, pack['eyes']) and np.array_equal(folds, pack['folds'])
                and not (eyes*folds).any(), 'Unexpected anatomical guide')
    kernel = np.ones((3, 3), np.uint8)
    allowed = (eyes+folds > 0) & (structure < .99)
    allowed &= cv.erode(skin.astype('uint8'), kernel, borderType=cv.BORDER_CONSTANT) > 0
    lum = cv.cvtColor(base[area][..., :3], cv.COLOR_RGB2GRAY)
    allowed &= (cv.morphologyEx(lum, cv.MORPH_GRADIENT, kernel) < 22) & (lum > 28) & (lum < 240)
    chroma = cv.cvtColor(base[area][..., :3], cv.COLOR_RGB2YCrCb)[..., 1:]
    core = skin & (w > .35)
    if core.any():
        center = np.median(chroma[core], axis=0)
        allowed &= np.linalg.norm(chroma-center, axis=2) < 15
    else:
        allowed.fill(False)
    require(lift.shape == w.shape and np.isfinite(lift).all() and lift.min() >= 0
            and lift.max() <= 7 and not lift[~allowed].any(), 'Plan exceeds permitted region')
    permitted = np.zeros(weights.shape, bool)
    permitted[area] = allowed
    measure = allowed & (w > .35)
    before = texture(base[area], w, d, measure)
    candidates, levels = [], {}
    last = np.zeros_like(w)
    for level, factor in prior.LEVELS.items():
        shift = np.rint(lift*factor).astype('int16')
        require((shift >= last).all(), 'Strength order')
        last = shift
        path = result/('portrait_'+level+'.png')
        require(path.exists() == bool(shift.any()), 'Unexpected or missing output')
        image = prior.decode(path) if shift.any() else native
        face = np.rot90(image[y:b, x:r], turn)
        total = prior.validate_delta(original, face, weights > 0)
        extra = prior.validate_delta(base, face, permitted)
        require(np.array_equal(extra[area], shift) and not extra[blocked].any(), 'Wrong relief')
        # Restore the unedited ROI and compare every other native pixel.
        face = face.copy()
        if shift.any():
            image = image.copy()
            image[y:b, x:r] = np.rot90(base, -turn)
            require(np.array_equal(native, image), 'Changes outside target crop')
        expected = native.copy()
        expected[y:b, x:r] = np.rot90(face, -turn)
        count = int(np.count_nonzero(shift))
        require(report['levels'][level] == dict(changed=count, pixel_hash=hashlib.sha256(expected).hexdigest()),
                'Bad decoded pixel hash')
        after = texture(face[area], w, d, measure)
        levels[level] = dict(changed=count, eyes=int(np.count_nonzero(shift[eyes > 0])),
                             folds=int(np.count_nonzero(shift[folds > 0])), max_step=int(shift.max()),
                             total_max=int(np.abs(total).max()), protected_changes=0,
                             texture_ratio=round(after/before, 5) if before > .05 else None)
        candidates.append(face)
    record = dict(round=name, folder=folder.name, source=row['source'], levels=levels)
    if last.any():
        diff = candidates[-1][..., 0].astype(np.int16)-base[..., 0]
        record['crop_xy_size'] = crop_strip(work/'crops'/(name+'.png'), base, candidates, diff)
    return record


def audit(job):
    cv.setNumThreads(2)
    work = job/'work'
    trial = read(work/'trials.json')
    source = cz.project.open(Path(trial['source']))
    require(trial['version'] == 'M6.6.3' and trial['region'] in ('eyes', 'folds', 'both')
            and trial['evaluation'] == digest(source/'work/evaluation.json')
            and trial['worker'] == digest(work/'relief.py'), 'Changed trial')
    _, pairs = batch.prior.source_rows(source)
    candidates = [(r, s) for r, s in pairs if r['state'] == 'candidate']
    require(len(pairs)-len(candidates) == trial['skipped'], 'Wrong skip count')
    (work/'crops').mkdir()
    rows = [verify(work, source, trial, rec, row, item)
            for rec, (row, item) in zip(trial['records'], candidates, strict=True)]
    levels = {}
    for level in prior.LEVELS:
        a = [r['levels'][level] for r in rows]
        ratios = [s['texture_ratio'] for s in a if s['texture_ratio'] is not None]
        levels[level] = dict(outputs=sum(s['changed'] > 0 for s in a),
                             eye_faces=sum(s['eyes'] > 0 for s in a),
                             fold_faces=sum(s['folds'] > 0 for s in a),
                             eyes=sum(s['eyes'] for s in a), folds=sum(s['folds'] for s in a),
                             max_step=max((s['max_step'] for s in a), default=0),
                             total_max=max((s['total_max'] for s in a), default=0),
                             texture_median=median(ratios) if ratios else None)
    summary = dict(scanned=len(rows), skipped=trial['skipped'], region=trial['region'],
                   replay=trial['replay'], levels=levels)
    write(work/'evaluation.json', dict(ok=True, summary=summary, rows=rows))
    print(summary, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    audit(cz.project.open(parser.parse_args().job))
