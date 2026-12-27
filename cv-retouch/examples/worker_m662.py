"""Restricted preview and explicit selection worker, bundled with spots_m662."""
import hashlib
import json
from pathlib import Path
import sys

import changzhao as cz
from changzhao.run import digest
from PIL import Image


def pixel_hash(a):
    return hashlib.sha256(np.ascontiguousarray(a)).hexdigest()


def select_ids(ids, total):
    check(ids and all(type(i) is int and 1 <= i <= total for i in ids)
          and len(set(ids)) == len(ids), 'Expected distinct local point IDs')
    return ids


def compose(base, edits):
    out = base.copy()
    used = np.zeros(base.shape[:2], bool)
    for area, tile in edits:
        before = base[area]
        check(tile.shape == before.shape and tile.dtype == np.uint8 and
              np.array_equal(before[..., 3:], tile[..., 3:]), 'Tile mismatch')
        changed = np.any(before != tile, axis=2)
        check(not used[area][changed].any(), 'Overlapping corrections')
        used[area][changed] = True
        out[area][changed] = tile[changed]
    return out


def native(full, report, face):
    x, y, r, b = report['roi_xyxy']
    turn = report['quarter_turn']
    check(turn in (-1, 0, 1, 2) and 0 <= x < r <= full.shape[1] and 0 <= y < b <= len(full),
          'Bad orientation or ROI')
    tile = np.rot90(face, -turn)
    check(tile.shape == full[y:b, x:r].shape, 'Wrong face dimensions')
    result = full.copy()
    result[y:b, x:r] = tile
    return result


def load_ticket(source, path, sha):
    check(digest(path) == sha, 'Ticket changed')
    doc = json.loads(path.read_text('utf8'))
    check(doc['input_sha256'] == digest(source), 'Portrait changed')
    files = {}
    for key, item in doc['files'].items():
        files[key] = Path(item['path'])
        check(digest(files[key]) == item['sha256'], 'Changed input '+key)
    report = json.loads(files['report'].read_text('utf8'))
    check(report['version'] == 'M6.6.1' and report['state'] == 'candidate'
          and report['chosen'] == doc['subject'], 'Expected the same M6.6.1 subject')
    with np.load(files['guards']) as pack:
        weight = pack['weights']
    original, base = [np.asarray(Image.open(files[k])) for k in ('original', 'balanced')]
    check(original.shape == base.shape and base.shape[:2] == weight.shape, 'Wrong support')
    return doc, report, original, base, weight


def positions(report, original, weight):
    x, y, right, bottom = report['patch_xyxy']
    patch = np.s_[y:bottom, x:right]
    points = detect(original[patch][..., :3], weight[patch], report['eye_px'],
                    report['spots']['points'])
    return [dict(p, x=p['x']+x, y=p['y']+y, id=i) for i, p in enumerate(points, 1)]


def area_for(point):
    x, y, pad = point['x'], point['y'], 2*point['radius']
    return np.s_[y-pad:y+pad+1, x-pad:x+pad+1]


def run(source, path, sha):
    cv.setNumThreads(1)
    doc, report, original, base, weight = load_ticket(source, path, sha)
    points = positions(report, original, weight)
    selected = doc.get('selection')
    if selected is not None:
        check(points == selected['points'] and selected['level'] in LEVELS, 'Preview no longer matches')
        ids = select_ids(selected['ids'], len(points))
        edits = []
    else:
        ids = range(1, len(points)+1)
    results = []
    for i in ids:
        point = points[i-1]
        area = area_for(point)
        plan = correction(original[area], base[area], weight[area], point)
        hashes = {}
        for level in ([selected['level']] if selected else LEVELS):
            tile = render(base[area], plan, level)
            hashes[level] = pixel_hash(tile)
            if selected:
                check(hashes[level] == selected['hashes'][str(i)], 'Different preview pixels')
                edits.append((area, tile))
            else:
                cz.save(tile, f'p{i}-{level}.png')
        results.append(dict(point=point, hashes=hashes))
    record = dict(round=doc['round'], subject=doc['subject'], results=results)
    if selected:
        full = cz.load(source)
        check(pixel_hash(native(full, report, base)) == report['levels']['balanced']['pixel_hash'],
              'Full portrait does not match')
        face = compose(base, edits)
        check(not np.array_equal(face, base), 'No visible changes for this selection')
        result = native(full, report, face)
        record.update(pixel_hash=pixel_hash(result), level=selected['level'])
        cz.save(result, 'portrait.png')
    with Path('spots.json').open('x', encoding='utf8') as out:
        json.dump(record, out, indent=2, allow_nan=False)


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
