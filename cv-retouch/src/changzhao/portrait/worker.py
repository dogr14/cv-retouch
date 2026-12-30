"""Restricted M6.7 execution. Frozen together with the recipe schema and pixel kernels."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw

import changzhao as cz
from changzhao.run import digest


def pixels(a):
    return hashlib.sha256(np.ascontiguousarray(a)).hexdigest()


def spot_correction(rgb, weight, d, meta):
    """Keep every warning for manual review, including former automatic lifts."""
    delta, confidence = detect_shadows(rgb, weight, d, meta)
    for point in meta['spots']['points']:
        point['applied'] = False
    meta['spots'].update(applied=0, pixels=0, max_lift=0.)
    return np.zeros_like(delta), confidence


def checked_delta(original, current, weight, change, cap, blocked=None):
    if change.shape == weight.shape:
        change = np.repeat(change[..., None], 3, axis=2)
    if (change.shape != current[..., :3].shape or not np.isfinite(change).all()
            or np.abs(change).max() > cap or (np.rint(change) != change).any()):
        raise ValueError('Invalid stage delta')
    change = change.astype('i2')
    rgb = current[..., :3].astype('i2') + change
    edited = change.any(2)
    if (edited[weight <= 0].any() or (blocked is not None and edited[blocked].any())
            or (original[..., 3:][edited] != 255).any()
            or (rgb[edited] >= 255).any() or (rgb[edited] <= 0).any()
            or np.abs(rgb-original[..., :3]).max() > 14):
        raise ValueError('Unsafe stage result')
    return change


def spot_preview(original, base, weight, d, prior, approval):
    points = detect(original[..., :3], weight, d, prior)
    board = Image.fromarray(base[..., :3])
    pen = ImageDraw.Draw(board)
    delta = np.zeros_like(base[..., :3], 'i2')
    previews = []
    for index, point in enumerate(points, 1):
        x, y, r = point['x'], point['y'], point['radius']
        pad = 2*r
        area = np.s_[y-pad:y+pad+1, x-pad:x+pad+1]
        plan = correction(original[area], base[area], weight[area], point)
        tile = render(base[area], plan, 'balanced')
        previews.append(dict(id=index, point=point, hash=pixels(tile)))
        pen.ellipse((x-pad, y-pad, x+pad, y+pad), outline='#ffb32b', width=1)
        pen.text((x+pad, max(0, y-pad-10)), str(index), fill='white', stroke_width=1,
                 stroke_fill='black')
        cz.save(np.hstack((base[area], tile)), f'spot-{index}.png')
        if index in approval.get('ids', []):
            if delta[area].any():
                raise ValueError('Overlapping spot selection')
            delta[area] = tile[..., :3].astype('i2')-base[area][..., :3]
    if points:
        cz.save(np.asarray(board), 'spots.png')
    if 'ids' in approval:
        ids = approval['ids']
        if (not ids or any(type(i) is not int or not 1 <= i <= len(points) for i in ids)
                or len(set(ids)) != len(ids) or approval['previews'] != previews
                or approval['before'] != pixels(base)):
            raise ValueError('Spot preview mismatch')
    return delta, previews


def neck_reference(face, points, distance, other, weights, core, request):
    if not request:
        return np.zeros(2, 'f'), dict(reason='off')
    scores = neck_scores(face, points, distance)
    neck = neck_mask666(face, points, distance, other, scores)
    if neck[weights > 0].any() or neck[other].any():
        raise ValueError('Neck overlaps a face')
    target, info = neck_match666(core, face[neck], distance)
    info['mask'] = pixels(neck)
    preview = face[..., :3].copy()
    preview[neck] = preview[neck]*.45 + [135, 88, 10]
    cz.save(cz.compare(face[..., :3], preview, size=650), 'neck.png')
    return target, info


def process(image, ref, folder, steps, inspect_neck, approval):
    face, weights, points, d = read_face(folder, image, ref)
    if (not np.isfinite(weights).all() or weights.min() < 0 or weights.max() > 1
            or not (weights > .35).any() or not np.isfinite(points).all()):
        raise ValueError('Invalid guard data')
    x, y, width, height = cv.boundingRect((weights > 0).astype('uint8'))
    margin = max(12, round(.34*d))
    u, v = max(0, x-margin), max(0, y-margin)
    r, b = min(weights.shape[1], x+width+margin), min(weights.shape[0], y+height+margin)
    area = np.s_[v:b, u:r]
    original, w, p = face[area].copy(), weights[area], points-[u, v]
    current = original.copy()
    trace, layers = [], {}

    def apply_step(name, change, cap, blocked=None, **details):
        mode = steps.get(name, 'balanced' if approval.get('ids') else 'off')
        before = pixels(current)
        layer = checked_delta(original, current, w, change, cap, blocked)
        count = int(layer.any(2).sum())
        if mode == 'off' and count:
            raise ValueError('Disabled stage changed pixels')
        current[..., :3] = current[..., :3].astype('i2') + layer
        if count:
            layers[name] = layer.astype('i1')
        state = 'off' if mode == 'off' else ('changed' if count else 'unchanged')
        trace.append(dict(stage=name, level=mode, state=state, changed=count, before=before,
                          after=pixels(current), max_step=int(np.abs(layer).max()), **details))

    # The skin plan also produces the protection maps used by later stages.
    rgb = original[..., :3]
    fields, meta = skin_plan(rgb, w, d, p)
    adapt_tone(rgb, w, d, p, fields, meta)
    protect_structure(rgb, w, d, fields, meta)
    edge, spots = fields['structure'], fields['confidence']
    skin = fields['peak']*STRENGTH[steps['skin']]
    apply_step('skin', np.rint(skin), 14)
    factor = STRENGTH[steps['recovery']]
    if factor:
        recover_shadows(rgb, w, d, fields, meta)
    # Quantize once for the sum. Equal levels reproduce M6.6.1 exactly.
    combined = skin + fields.get('recovery', 0)*factor
    if factor and steps['recovery'] == steps['skin']:
        combined = fields['peak']*factor
    apply_step('recovery', np.rint(combined)-np.rint(skin), 3)
    zero = np.zeros_like(w)
    factor = STRENGTH[steps['relief']]
    if factor:
        lift, eye, fold = relief(original, current, w, p, d, edge, spots)
    else:
        lift = zero
        eye, fold = guides(p, d, (w > 0) & (spots == 0))
    reserved = (eye > 0) | (fold > 0)
    apply_step('relief', np.rint(lift*factor), 7, ~reserved | (spots > 0))
    blocked = reserved | (spots > 0)
    factor = STRENGTH[steps['sculpt']]
    shift, stats = zero, {}
    if factor:
        delta, regions, stats = sculpt(original, current, w, p, d, edge, spots, reserved)
        if delta[regions == 0].any():
            raise ValueError('Sculpt outside planes')
        shift = np.rint(delta*factor)
    apply_step('sculpt', shift, 8, blocked, analysis=stats)
    factor = STRENGTH[steps['color']]
    shift, stats = zero, {}
    if factor:
        plan, stats = chroma665(original, current, w, edge, spots, reserved, d)
        shift = shift665(plan, factor)
    apply_step('color', shift, 6, blocked, analysis=stats)
    factor = FINISH[steps['finish']]
    shift, stats, neck = zero, {}, dict(reason='off')
    if factor:
        light, support, previous = skin666(original, current, w, edge, spots, reserved)
        with np.load(folder/'guards.npz') as data:
            target, neck = neck_reference(face, points, d, data['other_faces'], weights,
                                          current[support > .35], inspect_neck)
        if 'neck' in approval:
            if neck != approval['neck'] or neck['reason'] != 'matched':
                raise ValueError('Neck reference no longer matches the reviewed sample')
        else:
            target.fill(0)
        plan, stats = finish666(current, light, support, previous, d, target)
        shift = steps666(plan, factor)
        if shift.min() < 0 or shift[support <= 0].any():
            raise ValueError('Invalid finish support')
    apply_step('finish', shift, 13, blocked, analysis=stats, neck=neck,
               neck_confirmed='neck' in approval)
    manual, previews = spot_preview(original, current, w, d, meta['spots']['points'], approval)
    apply_step('spots', manual, 8, ids=approval.get('ids', []))
    after = face.copy()
    after[area] = current
    cz.save(cz.compare(face, after, size=700), 'review.png')
    x, y, right, bottom = ref['roi_xyxy']
    image[y:bottom, x:right] = np.rot90(after, -ref['quarter_turn'])
    np.savez_compressed('layers.npz', **layers)
    changed = int((current != original).any(2).sum())
    if changed:
        cz.save(image, 'portrait.png')
    return dict(state='candidate' if changed else 'unchanged', trace=trace,
                patch=[u, v, r, b], changed=changed, pixel_hash=pixels(image),
                spot_previews=previews, max_total=int(np.abs(current.astype('i2')-original).max()))


def run_pipeline(source, ticket, checksum):
    cv.setNumThreads(1)
    if digest(ticket) != checksum:
        raise ValueError('Changed M6.7 ticket')
    doc = json.loads(ticket.read_text('utf8'))
    evidence = ticket.parent/'evidence.json'
    ref = load_protection(source, evidence, doc['evidence'])
    recipe = validate_recipe(doc['recipe'])
    shutil.copyfile(ticket.parent/'subjects.png', 'subjects.png')
    report = dict(version='M6.7', subject=ref['chosen'], input_sha256=digest(source),
                  recipe=recipe, state=ref['state'], selection=ref['selection'])
    if ref['state'] == 'candidate' and ref['mesh']['reason'] == 'verified':
        report.update(process(cz.load(source), ref, ticket.parent, recipe['steps'],
                              doc['inspect_neck'], doc['approval']))
    elif not ref['state'].startswith('skip_'):
        raise ValueError('Expected verified mesh or explicit skip')
    with Path('report.json').open('x', encoding='utf8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == '__main__':
    run_pipeline(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
