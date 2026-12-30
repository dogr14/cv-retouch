"""Package verified M6.6–M6.6.6 native pixels for an offline, local-only review."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

import changzhao as cz
from changzhao.run import digest
import numpy as np
from PIL import Image

STAGES = ('M6.6', 'M6.6.1', 'M6.6.3', 'M6.6.4', 'M6.6.5', 'M6.6.6')
LEVELS = ('light', 'balanced', 'strong')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text('utf8'))


def load_chain(job):
    """Follow recorded parent projects. Never pair rows by photograph name."""
    work = cz.project.open(job)/'work'
    chain = {}
    for stage in reversed(STAGES):
        ev = read(work/'evaluation.json')
        require(ev['ok'] is True, f'Unaudited {stage}')
        basic = stage in STAGES[:2]
        doc = read(work/('cohort.json' if basic else 'trials.json'))
        if basic:
            require(ev['summary']['worker'] == doc['script_sha256'] == digest(work/'skin.py'),
                    'Skin version mismatch')
            records = ev['rows']
            parent, checksum = doc['previous'], doc['previous_sha256']
        else:
            require(doc['version'] == stage and doc['skipped'] == ev['summary']['skipped']
                    and len(doc['records']) == ev['summary']['scanned'], 'Trial mismatch')
            records = doc['records']
            for rec, checked in zip(records, ev['rows'], strict=True):
                require(rec['round'] == checked['round'], 'Wrong audit order')
            parent = doc.get('previous') or doc['source']
            checksum = doc.get('evaluation')
        index = {row['round']: row for row in records}
        require(len(index) == len(records), 'Duplicate round')
        chain[stage] = work, index
        if stage == STAGES[1]:
            samples = doc['samples']
        if stage != STAGES[0]:
            work = cz.project.open(Path(parent))/'work'
            if checksum:
                require(digest(work/'evaluation.json') == checksum, 'Changed upstream audit')
    rounds = [f'{i:03}-skin{i}' for i in range(1, len(samples)+1)]
    candidates = [k for k, s in zip(rounds, samples) if s['state'] == 'candidate']
    for stage, (_, index) in chain.items():
        require(list(index) == (rounds if stage in STAGES[:2] else candidates),
                f'Inconsistent cohort in {stage}')
    return chain, list(zip(rounds, samples))


def oriented_box(shape, box, turn):
    h, w = shape[:2]
    x, y, r, b = box
    require(0 <= x < r <= w and 0 <= y < b <= h, 'Bad crop')
    for _ in range(turn % 4):
        x, y, r, b = y, w-r, b, w-x
        w, h = h, w
    return x, y, r, b


def verify_crop(path, original, box, pixel_hash):
    """Validate the full render and prove that a single crop reconstructs it."""
    x, y, r, b = box
    with Image.open(path) as im:
        pixels = np.asarray(im)
    require(pixels.shape == original.shape and pixels.dtype == original.dtype
            and hashlib.sha256(pixels).hexdigest() == pixel_hash, f'Changed PNG {path}')
    for part in (np.s_[:y], np.s_[b:], np.s_[y:b, :x], np.s_[y:b, r:]):
        require(np.array_equal(pixels[part], original[part]), 'Pixels outside crop')
    tile = pixels[y:b, x:r]
    require(np.array_equal(tile[..., 3:], original[y:b, x:r, 3:]), 'Alpha changed')
    return tile.copy()


def baseline(stage, level):
    if stage == 'M6.6':
        return 'original'
    prev = STAGES[STAGES.index(stage)-1]
    return prev + '/' + (level if stage == 'M6.6.1' else 'balanced')


def save_png(path, image):
    Image.fromarray(image).save(path, compress_level=2)
    return path.name


def variants(chain, name, sample, source, out, box, turn):
    x, y, r, b = box
    crops = {'original': source[y:b, x:r].copy()}
    assets = {'original': None}
    variants = {}
    for stage in STAGES:
        work, index = chain[stage]
        rec = index[name]
        folder = work/rec.get('folder', name)
        result = folder/'result'
        require(folder.resolve().parent == work and
                read(folder/'round.json')['input_sha256'] == sample['input_sha256'], 'Wrong source')
        report = read(result/'report.json')
        if stage in STAGES[:2]:
            require(report == rec['report'] and report['chosen'] == sample['subject']
                    and report['roi_xyxy'] == box and report['quarter_turn'] == turn
                    and report['version'] == stage, 'Changed skin report')
        else:
            require(report['round'] == name and report['subject'] == sample['subject']
                    and digest(work/f'ticket-{name}.json') == rec['ticket'], 'Wrong subject')
            if 'report' in rec:
                require(digest(result/'report.json') == rec['report'], 'Changed candidate report')
        for level in LEVELS:
            key = stage + '/' + level
            ref = baseline(stage, level)
            suffix = 'editorial' if stage == STAGES[-1] and level == 'strong' else level
            entry = report['levels'][suffix]
            path = result/f'portrait_{suffix}.png'
            if path.exists():
                crop = verify_crop(path, source, box, entry['pixel_hash'])
            else:
                require(entry.get('changed', -1) == 0 and
                        entry['pixel_hash'] == variants[ref]['hash'], 'Missing variant')
                crop = crops[ref]
            changed = (crop != crops[ref]).any(2)
            count = int(changed.sum())
            if stage not in STAGES[:2]:
                expected = entry['dodge']+entry['burn'] if stage == 'M6.6.4' else entry['changed']
                require(count == expected, 'Wrong reference or count')
            tile, mask = assets[ref], None
            if count:
                stem = stage.replace('.', '')+'-'+level
                tile = save_png(out/(stem+'.png'), np.rot90(crop, turn))
                overlay = np.zeros((*changed.shape, 4), 'uint8')
                overlay[changed] = (255, 149, 48, 180)
                mask = save_png(out/(stem+'-mask.png'), np.rot90(overlay, turn))
            crops[key], assets[key] = crop, tile
            variants[key] = dict(base=ref, changed=count, tile=tile, mask=mask, hash=entry['pixel_hash'])
    save_png(out/'face.png', np.rot90(crops['original'], turn))
    return variants, report['neck']['reason']


def build(job, labels):
    chain, pairs = load_chain(job)
    template = Path(__file__).with_name('review_m667')
    files = ('review.css', 'review.js', 'index.html')
    require(all((template/file).is_file() for file in files), 'Incomplete review template')
    require(bool(pairs), 'Empty cohort')
    work = cz.project.create('M667-review')/'work'
    print(work, flush=True)
    rows = []
    for name, sample in pairs:
        uid = name[:3]
        out = work/uid
        out.mkdir()
        src = Path(sample['source'])
        require(digest(src) == sample['input_sha256'], 'Source changed')
        skin, index = chain['M6.6.1']
        row = index[name]
        report = row['report']
        require(row['input_sha256'] == sample['input_sha256'] and row['state'] == sample['state']
                and report['chosen'] == sample['subject'], 'Mismatched row')
        label = labels.get(uid, {})
        if labels:
            require(label['hash'] == sample['input_sha256'] and label['subject'] == sample['subject'],
                    'Labels belong to a different cohort')
        turn = report.get('quarter_turn', label.get('turn', 0))
        source = cz.load(src)
        save_png(out/'original.png', np.rot90(source, turn))
        item = dict(id=uid, photo=src.name, hash=sample['input_sha256'], subject=sample['subject'],
                    state=sample['state'], selection=report['selection'], group=sample['group'],
                    turn=turn, scene=label.get('scene', sample['group']), tags=label.get('tags', []),
                    manual_spots=False, variants={})
        subjects = skin/name/'result/subjects.png'
        if subjects.exists():
            shutil.copyfile(subjects, out/'subjects.png')
            item['subjects'] = 'subjects.png'
        if row['state'] == 'candidate':
            box = report['roi_xyxy']
            item['box'] = oriented_box(source.shape, box, turn)
            item['eye'] = round(report['eye_px'], 1)
            item['variants'], item['neck'] = variants(chain, name, sample, source, out, box, turn)
            shutil.copyfile(chain[STAGES[-1]][0]/'references'/(name+'.png'), out/'neck.png')
        rows.append(item)
        print(name, item['state'], flush=True)
        del source
    manifest = dict(version='M6.6.7', stages=STAGES, levels=LEVELS, rows=rows,
                    audits={k: dict(project=w.parent.name, sha256=digest(w/'evaluation.json'))
                            for k, (w, _) in chain.items()})
    encode = json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2)
    (work/'manifest.json').write_text(encode, encoding='utf8')
    (work/'data.js').write_text('const cohort = '+encode+';\n', encoding='utf8')
    for file in files:
        shutil.copyfile(template/file, work/file)
    print(work/'index.html')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path, help='Audited M6.6.6 project')
    parser.add_argument('--labels', type=Path, help='Local scene labels keyed by three-digit round')
    args = parser.parse_args()
    build(args.job, read(args.labels) if args.labels else {})
