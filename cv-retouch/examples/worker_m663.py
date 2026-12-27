"""Restricted M6.6.3 worker. Bundled with relief_m663.py by batch_m663.py."""
import hashlib
import json
from pathlib import Path
import sys

import changzhao as cz
from changzhao.run import digest


def pixel_hash(image):
    return hashlib.sha256(np.ascontiguousarray(image)).hexdigest()


def load_inputs(source, path, key):
    if digest(path) != key:
        raise ValueError('Changed relief ticket')
    doc = json.loads(path.read_text('utf8'))
    files = {}
    for name, item in doc['files'].items():
        files[name] = Path(item['path'])
        if digest(files[name]) != item['sha256']:
            raise ValueError('Changed evidence '+name)
    report = json.loads(files['report'].read_text('utf8'))
    if (digest(source) != doc['input_sha256'] or report['chosen'] != doc['subject']
            or report['state'] != 'candidate' or report['version'] != 'M6.6.1'):
        raise ValueError('Expected the audited M6.6.1 subject')
    image = cz.load(source)
    x, y, r, b = report['roi_xyxy']
    turn = report['quarter_turn']
    if not (0 <= x < r <= image.shape[1] and 0 <= y < b <= len(image) and turn in (0, 1, -1, 2)):
        raise ValueError('Invalid source crop')
    face = np.rot90(image[y:b, x:r], turn)
    u, v, right, bottom = report['patch_xyxy']
    area = np.s_[v:bottom, u:right]
    original = face[area].copy()
    with np.load(files['guards']) as data:
        weight = data['weights'][area].copy()
        points = data['points68']-[u, v]
    with np.load(files['plan']) as plan:
        shift = np.rint(.73*plan['peak']).astype(np.int16)
        structure, confidence = plan['structure'], plan['confidence']
    base = original.copy()
    base[..., :3] = original[..., :3].astype(np.int16)+shift[..., None]
    face[area] = base
    if pixel_hash(image) != report['levels']['balanced']['pixel_hash']:
        raise ValueError('Reconstructed baseline differs from approved input')
    return doc, report, image, face[area], original, base, weight, points, structure, confidence


def run(source, path, key):
    cv.setNumThreads(1)
    doc, ref, image, view, original, base, w, p, edge, spots = load_inputs(source, path, key)
    lift, eye, fold = relief(original, base, w, p, ref['eye_px'], edge, spots, doc['region'])
    np.savez_compressed('relief.npz', lift=lift, eyes=eye, folds=fold)
    report = dict(round=doc['round'], subject=doc['subject'], region=doc['region'], levels={})
    for name, strength in STRENGTHS.items():
        shift = np.rint(lift*strength).astype(np.int16)
        changed = shift > 0
        result = base[..., :3].astype(np.int16)+shift[..., None]
        if (shift.min() < 0 or shift.max() > 7 or shift[w <= 0].any()
                or np.abs(result-original[..., :3]).max() > 14
                or (result[changed] >= 255).any() or (result[changed] <= 0).any()):
            raise ValueError('Invalid relief shift')
        view[..., :3] = result
        if changed.any():
            cz.save(image, 'portrait_'+name+'.png')
        report['levels'][name] = dict(changed=int(changed.sum()), pixel_hash=pixel_hash(image))
    with Path('report.json').open('x', encoding='utf8') as f:
        json.dump(report, f, indent=2, allow_nan=False)


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
