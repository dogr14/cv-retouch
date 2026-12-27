"""Review only verified crop pixels. Compose explicit selections on the same subject."""
import argparse
import hashlib
import importlib.util
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import changzhao as cz
from changzhao.run import digest, execute


spec = importlib.util.spec_from_file_location('batch_m662', Path(__file__).with_name('batch_m662.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
read, write, require = batch.read, batch.write, batch.require
decode = batch.helpers.audit.decode
levels = ('light', 'balanced', 'strong')


def code_api():
    # Use the current local implementation only. Never execute code from a review.
    namespace = {'__name__': 'verify'}
    exec(batch.assemble(), namespace)
    return namespace


def validate(original, base, tile, weight, point, previous):
    r = point['radius']
    require(original.shape == base.shape == tile.shape and weight.shape == base.shape[:2]
            and weight.shape == (4*r+1,)*2 and (weight > .15).all()
            and np.array_equal(tile[..., 3:], base[..., 3:]) and (tile[..., 3:] == 255).all(),
            'Unexpected window or alpha')
    yy, xx = np.ogrid[-2*r:2*r+1, -2*r:2*r+1]
    diff = tile[..., :3].astype(np.int16)-base[..., :3]
    total = tile[..., :3].astype(np.int16)-original[..., :3]
    changed = np.any(diff != 0, axis=2)
    require(not changed[xx*xx+yy*yy >= (1.4*r)**2].any() and np.abs(total).max() <= 14
            and diff.min() >= -4 and diff.max() <= 8 and (diff*previous >= 0).all()
            and (np.abs(diff) >= np.abs(previous)).all(), 'Unsafe range, support or order')
    if point['kind'] == 'prior_review':
        require((diff[..., :1] == diff).all() and diff.min() >= 0 and diff.max() <= 7,
                'Unexpected chroma shift on a prior mark')
    require(((tile[..., :3][changed] > 0) & (tile[..., :3][changed] < 255)).all(), 'Clipping')
    return diff, dict(changed=int(changed.sum()), max_step=int(np.abs(diff).max()),
                      total_max=int(np.abs(total).max()), pixel_hash=hashlib.sha256(tile).hexdigest())


def proof(path, face, point, trials):
    x, y, r = point['x'], point['y'], point['radius']
    side = 176
    board = Image.new('RGB', (5*side+16, side+32), '#14181e')
    draw = ImageDraw.Draw(board)
    base = Image.fromarray(face[..., :3])
    area = (x-22, y-22, x+22, y+22)
    images = [base.crop((x-88, y-88, x+88, y+88)), base.crop(area)]
    for tile in trials:
        crop = base.crop(area)
        crop.paste(Image.fromarray(tile[..., :3]), (22-2*r, 22-2*r))
        images.append(crop)
    for i, (label, img) in enumerate(zip(('Context 1x', 'M6.6.1 4x', 'Light 4x',
                                          'Balanced 4x', 'Strong 4x'), images)):
        left = i*(side+4)
        board.paste(img.resize((side, side), Image.Resampling.NEAREST), (left, 32))
        draw.text((left+5, 9), label, fill='#edf2fc')
    draw.ellipse((88-r-3, 120-r-3, 88+r+3, 120+r+3), outline='#4bf4db')
    board.save(path)


def verify_record(job, record, api, make_proofs=False):
    work = job/'work'
    name, folder = record['round'], record['folder']
    require(Path(folder).name == folder and folder not in ('.', '..')
            and Path(name).name == name, 'Unexpected record path')
    ticket = work/('ticket-'+name+'.json')
    trial = work/folder
    result = trial/'result'
    manifest = read(trial/'round.json')
    require(digest(result/'spots.json') == record['report']
            and manifest['args'] == [str(ticket), record['ticket']]
            and digest(trial/'task.py') == manifest['script_sha256'] == digest(work/'spots.py'),
            'Preview record changed')
    doc, report, original, base, weight = api['load_ticket'](
        Path(manifest['source']), ticket, record['ticket'])
    saved = read(result/'spots.json')
    require(saved['round'] == doc['round'] == name and saved['subject'] == report['chosen']
            and manifest['input_sha256'] == doc['input_sha256'], 'Subject mismatch')
    expected = api['positions'](report, original, weight)
    rows = []
    require(len(list(result.glob('*.png'))) == 3*len(expected), 'Unexpected preview count')
    for p, item in zip(expected, saved['results'], strict=True):
        require(p == item['point'], 'Changed spot identity')
        area = api['area_for'](p)
        plan = api['correction'](original[area], base[area], weight[area], p)
        previous = 0
        tiles, stats = [], {}
        for level in levels:
            tile = decode(result/f"p{p['id']}-{level}.png")
            previous, info = validate(original[area], base[area], tile, weight[area], p, previous)
            require(info['pixel_hash'] == item['hashes'][level]
                    and np.array_equal(tile, api['render'](base[area], plan, level)),
                    'Preview differs from recomputation')
            tiles.append(tile)
            stats[level] = info
        if make_proofs:
            proof(work/'proofs'/f"{name}-p{p['id']}.png", base, p, tiles)
        rows.append(dict(point=p, levels=stats))
    return rows


def audit(job):
    work = job/'work'
    scan = read(work/'scan.json')
    source = cz.project.open(Path(scan['source']))
    require(scan['version'] == 'M6.6.2' and scan['worker'] == digest(work/'spots.py')
            and scan['evaluation'] == digest(source/'work/evaluation.json'), 'Stale review')
    _, pairs = batch.source_rows(source)
    expected = [row['round'] for row, _ in pairs if row['state'] == 'candidate']
    require(expected == [rec['round'] for rec in scan['records']], 'Incomplete cohort')
    api = code_api()
    (work/'proofs').mkdir()
    rows = {r['round']: verify_record(job, r, api, True) for r in scan['records']}
    points = [p for face in rows.values() for p in face]
    stats = [info for p in points for info in p['levels'].values()]
    summary = dict(scanned=len(rows), skipped=scan['skipped'], faces=sum(bool(f) for f in rows.values()),
                   prior=sum('prior_id' in p['point'] for p in points),
                   new=sum('prior_id' not in p['point'] for p in points),
                   color=sum(p['point']['kind'] != 'prior_review' for p in points),
                   tiles=len(stats), changed=sum(s['changed'] > 0 for s in stats),
                   max_step=max((s['max_step'] for s in stats), default=0),
                   total_max=max((s['total_max'] for s in stats), default=0),
                   replay=scan['replay'])
    write(work/'preview-audit.json', dict(ok=True, scan=digest(work/'scan.json'), summary=summary, rows=rows))
    print(summary, flush=True)
    return summary


def apply(job, name, ids, level):
    work = job/'work'
    verified = read(work/'preview-audit.json')
    scan = read(work/'scan.json')
    require(verified['ok'] and verified['scan'] == digest(work/'scan.json')
            and level in levels and name in verified['rows'], 'Invalid round, level or review')
    api = code_api()
    rows = verified['rows'][name]
    api['select_ids'](ids, len(rows))
    source = cz.project.open(Path(scan['source']))
    require(scan['evaluation'] == digest(source/'work/evaluation.json'), 'Changed source evaluation')
    frozen, pairs = batch.source_rows(source)
    row, item = next(pair for pair in pairs if pair[0]['round'] == name)
    record = next(r for r in scan['records'] if r['round'] == name)
    ticket = batch.ticket_for(source, row, item, frozen)
    require(ticket == read(work/('ticket-'+name+'.json')) and verify_record(job, record, api) == rows,
            'Reviewed inputs or pixels changed')
    ticket['selection'] = dict(ids=ids, level=level, points=[p['point'] for p in rows],
                               hashes={str(i): rows[i-1]['levels'][level]['pixel_hash'] for i in ids})
    # Reconstruct the expected native result without using the worker compositor.
    report = row['report']
    result = source/'work'/name/'result'
    face = decode(result/'balanced.png').copy()
    used = np.zeros(face.shape[:2], bool)
    for i in ids:
        p = rows[i-1]['point']
        tile = decode(work/record['folder']/'result'/f'p{i}-{level}.png')
        r = 2*p['radius']
        y, x = p['y'], p['x']
        sl = np.s_[y-r:y+r+1, x-r:x+r+1]
        mask = np.any(face[sl] != tile, axis=2)
        require(not used[sl].any(), 'Conflicting windows')
        face[sl][mask] = tile[mask]
        used[sl][mask] = True
    require(used.any(), 'No visible changes for this selection')
    expected = decode(result/'portrait_balanced.png').copy()
    x, y, r, b = report['roi_xyxy']
    expected[y:b, x:r] = np.rot90(face, -report['quarter_turn'])
    output = cz.project.create('M662-select')
    path = output/'work/selection.json'
    write(path, ticket)
    script = output/'work/spots.py'
    script.write_text(batch.assemble(), encoding='utf8')
    require(digest(script) == scan['worker'], 'Worker version changed')
    folder = execute(output, 'apply', script, item['source'], [str(path), digest(path)])
    portrait = folder/'result/portrait.png'
    require(np.array_equal(expected, decode(portrait)), 'Unexpected full-size changes')
    write(output/'work/evaluation.json', dict(ok=True, review=str(job), round=name, ids=ids,
                                              level=level, changed=int(used.sum()), sha256=digest(portrait)))
    return portrait


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    audit(cz.project.open(parser.parse_args().job))
