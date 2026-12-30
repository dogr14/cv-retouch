"""Compare an audited single trial with the same portrait in a batch and both replays."""
import argparse
import hashlib
import json
from pathlib import Path

import changzhao as cz
from changzhao.run import digest
import numpy as np
from PIL import Image


def read(path):
    return json.loads(path.read_text('utf8'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def evidence(job):
    work = cz.project.open(job)/'work'
    trial, audit = read(work/'trials.json'), read(work/'evaluation.json')
    require(audit['ok'] and trial['version'] == 'M6.6.6'
            and digest(work/'finish.py') == trial['worker'], 'Expected audited M6.6.6')
    for row, rec in zip(audit['rows'], trial['records'], strict=True):
        folder = work/rec['folder']
        task = read(folder/'round.json')
        ticket = work/('ticket-'+rec['round']+'.json')
        require(rec['round'] == row['round'] and rec['folder'] == row['folder']
                and digest(ticket) == rec['ticket'] and read(ticket)['subject'] == row['subject']
                and digest(folder/'result/report.json') == rec['report']
                and task['script_sha256'] == trial['worker']
                and digest(Path(task['source'])) == task['input_sha256'] == read(ticket)['input_sha256'],
                'Trial changed')
        key = (task['input_sha256'], row['subject'], trial['worker'], trial['light_only'])
        yield key, folder, trial['replay'] == folder.name


def signature(folder):
    result = folder/'result'
    report = read(result/'report.json')
    require(digest(result/'finish.npz') == report['plan_hash'], 'Changed plan')
    with np.load(result/'finish.npz') as fields:
        arrays = {k: (a.dtype.str, a.shape, hashlib.sha256(a.tobytes()).hexdigest())
                  for k, a in fields.items()}
    require(set(arrays) == {'plan', 'neck', 'target'}, 'Incomplete plan')
    base = read(Path(read(folder/'round.json')['args'][0]))['files']['baseline']
    require(digest(Path(base['path'])) == base['sha256'], 'Changed baseline')
    pixels = {}
    for level in ('light', 'balanced', 'editorial'):
        path = result/f'portrait_{level}.png'
        info = report['levels'][level]
        require(path.exists() == bool(info['changed']), 'Missing or redundant output')
        with Image.open(path if path.exists() else base['path']) as im:
            value = hashlib.sha256(im.tobytes()).hexdigest()
            require(value == info['pixel_hash'], 'PNG differs from report')
            pixels[level] = (im.mode, im.size, value)
    return dict(arrays=arrays, pixels=pixels, baseline=report['baseline_hash'], neck=report['neck'])


def compare(single, batch):
    (key, first, replay), = evidence(single)
    require(replay, 'Single trial has no replay')
    (second, repeated), = [(p, repeat) for other, p, repeat in evidence(batch) if key == other]
    expected = signature(first)
    for folder in (first, second):
        require(signature(folder) == expected, 'Single/batch mismatch')
        if folder == first or repeated:
            repeat, = folder.parent.glob('*-repeat')
            require(read(repeat/'round.json') == read(folder/'round.json')
                    and signature(repeat) == expected, 'Replay mismatch')
    return dict(single=str(first), batch=str(second), batch_replayed=repeated,
                input_sha256=key[0], subject=key[1], worker=key[2], **expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('single', type=Path)
    parser.add_argument('batch', type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.single, args.batch), indent=2))
