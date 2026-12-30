"""Restricted M6.6.6 process. Source is bundled with finish_m666.py."""
import hashlib
import json
from pathlib import Path
import sys
from PIL import Image

import changzhao as cz
from changzhao.run import digest


def neck_scores(roi, p, d):
    h, w = roi.shape[:2]
    cx, cy = p[8]
    box = (max(0, round(cx-1.15*d)), max(0, round(cy-1.4*d)),
           min(w, round(cx+1.15*d)), min(h, round(cy+.98*d)))
    pair = np.zeros((h, w, 2), 'f')
    for i, (x, y, r, b) in enumerate(((0, 0, w, h), box)):
        crop = np.ascontiguousarray(roi[y:b, x:r])
        scores, names, info = cz.segment(crop, gpu='RTX 2060', scores=True)
        if info['provider'] != 'DmlExecutionProvider' or not np.isfinite(scores).all():
            raise ValueError('Expected DirectML segmentation')
        part = scores[..., names.index('body_skin')].clip(0, 1)
        pair[y:b, x:r, i] = cz.mask(part, like=crop)
    return pair


def run(source, ticket, key):
    cv.setNumThreads(1)
    if digest(ticket) != key:
        raise ValueError('Changed ticket')
    doc = json.loads(ticket.read_text('utf8'))
    paths = {k: Path(v['path']) for k, v in doc['files'].items()}
    if (digest(source) != doc['input_sha256'] or
            any(digest(v) != doc['files'][k]['sha256'] for k, v in paths.items())):
        raise ValueError('Changed original or evidence')
    ref = json.loads(paths['report'].read_text('utf8'))
    x, y, r, b = ref['roi_xyxy']
    u, v, right, bottom = ref['patch_xyxy']
    turn, d = ref['quarter_turn'], ref['eye_px']
    area = np.s_[v:bottom, u:right]
    with Image.open(paths['baseline']) as im:
        image = np.array(im)
    if (hashlib.sha256(image).hexdigest() != doc['baseline_hash'] or ref['chosen'] != doc['subject']
            or ref['state'] != 'candidate' or turn not in (0, 1, -1, 2)):
        raise ValueError('Unexpected M6.6.5 baseline')
    face = np.rot90(image[y:b, x:r], turn)
    base = face[area].copy()
    with Image.open(paths['original']) as im:
        roi = np.asarray(im)
    with np.load(paths['guards']) as guards:
        w = guards['weights'][area]
        other, p = guards['other_faces'], guards['points68']
    with np.load(paths['relief']) as rel, np.load(paths['plan']) as pr:
        reserved = (rel['eyes'] > 0) | (rel['folds'] > 0)
        light, support, prev = skin666(roi[area], base, w, pr['structure'], pr['confidence'], reserved)
    frame666(p, d)
    if doc['light_only']:
        neck = np.zeros_like(other)
        target, match = np.zeros(2, 'f'), dict(reason='disabled', samples=0)
    else:
        scores = neck_scores(roi, p, d)
        neck = neck_mask666(roi, p, d, other, scores)
        target, match = neck_match666(base[support > .35], roi[neck], d)
    plan, stats = finish666(base, light, support, prev, d, target)
    if plan[support == 0].any():
        raise ValueError('Plan outside skin')
    np.savez_compressed('finish.npz', plan=plan, neck=neck, target=target)
    report = dict(version='M6.6.6', round=doc['round'], subject=doc['subject'],
                  baseline_hash=doc['baseline_hash'], plan_hash=digest(Path('finish.npz')),
                  light=stats, neck=match, levels={})
    for name, strength in LEVELS666.items():
        shift = steps666(plan, strength)
        changed = (shift != 0).any(2)
        rgb = base[..., :3].astype('i2')+shift
        if (np.abs(prev+shift).max() > 14 or shift.min() < 0 or shift.max() > 13
                or (rgb[changed] >= 255).any() or (base[..., 3:][changed] != 255).any()):
            raise ValueError('Excessive tone adjustment')
        face[area][..., :3] = rgb
        if changed.any():
            cz.save(image, 'portrait_'+name+'.png')
        report['levels'][name] = dict(changed=int(changed.sum()), pixel_hash=hashlib.sha256(image).hexdigest())
    with Path('report.json').open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2, allow_nan=False)


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
