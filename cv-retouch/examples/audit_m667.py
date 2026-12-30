"""Reconstruct offline review candidates in the source orientation and verify native pixels."""
import argparse
import hashlib
import json
from pathlib import Path

import changzhao as cz
from changzhao.run import digest
import numpy as np
from PIL import Image


def require(value, message):
    if not value:
        raise ValueError(message)


def decode(path):
    with Image.open(path) as im:
        return np.array(im)


def check_row(folder, row, sample):
    require(sample['input_sha256'] == row['hash'] == digest(Path(sample['source']))
            and row['subject'] == sample['subject'] and row['state'] == sample['state'],
            'Different source or selection')
    if row.get('subjects'):
        with Image.open(folder/'subjects.png') as im:
            im.verify()
    turn = row['turn']
    full = decode(folder/'original.png')
    require(np.array_equal(np.rot90(full, -turn), cz.load(sample['source'])), 'Original differs')
    if row['state'] != 'candidate':
        require(not row['variants'], 'Skipped record contains edits')
        return 0
    with Image.open(folder/'neck.png') as im:
        im.verify()
    x, y, r, b = row['box']
    original = full[y:b, x:r].copy()
    require(np.array_equal(decode(folder/'face.png'), original), 'Wrong face crop')
    variants = row['variants']
    require(len(variants) == 18, 'Expected six stages and three levels')
    for key, variant in variants.items():
        current = decode(folder/variant['tile']) if variant['tile'] else original
        full[y:b, x:r] = current
        pixels = np.ascontiguousarray(np.rot90(full, -turn))
        require(hashlib.sha256(pixels).hexdigest() == variant['hash'], f'Wrong pixels for {key}')
        del pixels
        ref = variant['base']
        tile = None if ref == 'original' else variants[ref]['tile']
        before = decode(folder/tile) if tile else original
        changed = (current != before).any(2)
        require(int(changed.sum()) == variant['changed'] and bool(variant['mask']) == bool(changed.any()),
                f'Wrong change count for {key}')
        if variant['mask']:
            require(np.array_equal(decode(folder/variant['mask'])[..., 3] > 0, changed),
                    f'Wrong mask for {key}')
    return len(variants)


def audit(job):
    work = cz.project.open(job)/'work'
    text = (work/'manifest.json').read_text('utf8')
    require((work/'data.js').read_text('utf8') == 'const cohort = '+text+';\n', 'Page data changed')
    data = json.loads(text)
    for file in ('index.html', 'review.css', 'review.js'):
        require((work/file).stat().st_size > 0, f'Missing {file}')
    for entry in data['audits'].values():
        parent = cz.project.open(work.parent.parent/entry['project'])/'work'
        require(digest(parent/'evaluation.json') == entry['sha256'], 'Parent audit changed')
    skin = data['audits']['M6.6.1']['project']
    cohort = work.parent.parent/skin/'work/cohort.json'
    samples = json.loads(cohort.read_text('utf8'))['samples']
    total = 0
    for i, (row, sample) in enumerate(zip(data['rows'], samples, strict=True), 1):
        require(row['id'] == f'{i:03}', 'Wrong row number')
        total += check_row(work/row['id'], row, sample)
        print(row['id'], row['state'], total, flush=True)
    print(dict(photos=len({r['hash'] for r in data['rows']}), rows=len(samples),
               variants=total, ok=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    audit(parser.parse_args().job)
