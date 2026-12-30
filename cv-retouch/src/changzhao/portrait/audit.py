"""Reconstruct every stage and check the delivered PNG against the source and face locks."""
import hashlib
import json
from pathlib import Path

import changzhao as cz
from changzhao.run import digest
import numpy as np
from PIL import Image

from .recipe import STEPS


def read(path):
    return json.loads(path.read_text('utf8'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pixels(array):
    return hashlib.sha256(np.ascontiguousarray(array)).hexdigest()


def check_evidence(source, ticket, key):
    require(digest(ticket) == key, 'Changed ticket')
    doc = read(ticket)
    evidence = ticket.parent/'evidence.json'
    require(digest(evidence) == doc['evidence'], 'Changed evidence')
    meta = read(evidence)
    require(digest(source) == meta['input_sha256'], 'Changed original')
    files = {'subjects.png', 'report.json'}
    if meta['state'] == 'candidate':
        files.update(('guards.npz', 'allowed.png'))
    require(set(meta['files']) == files and
            all(digest(ticket.parent/k) == v for k, v in meta['files'].items()), 'Changed protection')
    ref = read(ticket.parent/'report.json')
    require(ref['chosen'] == meta['subject'] and ref['state'] == meta['state'], 'Changed selection')
    return doc, meta, ref


def verify(folder, ticket, key, worker):
    task = read(folder/'round.json')
    source = Path(task['source'])
    doc, meta, ref = check_evidence(source, ticket, key)
    require(task['input_sha256'] == meta['input_sha256']
            and task['script_sha256'] == worker == digest(folder/'task.py')
            and task['args'] == [str(ticket), key], 'Wrong invocation')
    result = folder/'result'
    report = read(result/'report.json')
    require(report['recipe'] == doc['recipe'] and report['version'] == 'M6.7'
            and report['input_sha256'] == meta['input_sha256']
            and report['subject'] == ref['chosen'] and report['selection'] == ref['selection']
            and digest(result/'subjects.png') == meta['files']['subjects.png'], 'Wrong report')
    output = result/'portrait.png'
    if ref['state'].startswith('skip_'):
        require(report['state'] == ref['state'] and not output.exists()
                and not (result/'layers.npz').exists(), 'Unexpected output for skip')
        return report
    before = cz.load(source)
    x, y, r, b = ref['roi_xyxy']
    turn = ref['quarter_turn']
    face = np.rot90(before[y:b, x:r], turn)
    u, v, right, bottom = report['patch']
    require(0 <= u < right <= face.shape[1] and 0 <= v < bottom <= len(face), 'Bad patch')
    area = np.s_[v:bottom, u:right]
    view = face[area]
    original = view.copy()
    with np.load(ticket.parent/'guards.npz') as guards:
        w = guards['weights']
        locked = np.logical_or.reduce([guards[k] for k in ref['masks']])
        require(not w[locked].any(), 'Unlocked hard guard')
    with Image.open(ticket.parent/'allowed.png') as im:
        allowed = np.rot90(np.asarray(im.crop((x, y, r, b))) == 255, turn)
    allowed = (allowed & (w > 0) & ~locked)[area] & (original[..., 3:] == 255).all(2)
    with np.load(result/'layers.npz') as layers:
        require(set(layers.files) == {s['stage'] for s in report['trace'] if s['changed']},
                'Missing or extra stage')
        for name, record in zip((*STEPS, 'spots'), report['trace'], strict=True):
            level = doc['recipe']['steps'].get(name, 'balanced' if doc['approval'].get('ids') else 'off')
            require(record['stage'] == name and record['level'] == level
                    and record['before'] == pixels(view), 'Wrong stage or order')
            if name == 'spots':
                require(record['ids'] == doc['approval'].get('ids', []), 'Unapproved spot selection')
            if name == 'finish':
                require(record['neck_confirmed'] == ('neck' in doc['approval']), 'Wrong neck permission')
            if record['changed']:
                delta = layers[name]
                require(level != 'off' and record['state'] == 'changed'
                        and delta.dtype == np.int8 and delta.shape == view[..., :3].shape
                        and not delta[~allowed].any(), 'Unapproved change')
                rgb = view[..., :3].astype('i2') + delta
                changed = delta.any(2)
                require(changed.sum() == record['changed'] and rgb[changed].min() > 0
                        and rgb[changed].max() < 255 and np.abs(rgb-original[..., :3]).max() <= 14
                        and np.abs(delta.astype('i2')).max() == record['max_step'], 'Invalid change')
                if name in ('skin', 'recovery', 'relief', 'sculpt') or (
                        name == 'finish' and not record['neck_confirmed']):
                    require((delta == delta[..., :1]).all(), 'Unexpected tint')
                view[..., :3] = rgb
            else:
                require(record['state'] == ('off' if level == 'off' else 'unchanged'), 'Wrong off state')
            require(record['after'] == pixels(view), 'Stage reconstruction failed')
    count = int((view != original).any(2).sum())
    require(report['changed'] == count and report['state'] == ('candidate' if count else 'unchanged')
            and report['max_total'] == np.abs(view.astype('i2')-original).max()
            and output.exists() == bool(count) and report['pixel_hash'] == pixels(before),
            'Full reconstruction failed')
    if count:
        with Image.open(output) as im:
            require(im.format == 'PNG' and np.array_equal(np.asarray(im), before), 'Wrong native PNG')
    return report
