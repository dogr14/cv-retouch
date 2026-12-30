"""M6.9 restricted preview renderer. Each stage is relative to the same original."""
import json
from pathlib import Path
import sys

import numpy as np

import changzhao as cz
from changzhao.run import digest


def strength(shape, marks, origin):
    """Return editable strength in original image coordinates, with a soft circular falloff."""
    yy, xx = np.ogrid[:shape[0], :shape[1]]
    gain = np.ones(shape, 'f')
    for mark in marks:
        radius = mark['radius']
        distance = np.hypot(xx+origin[0]-mark['x'], yy+origin[1]-mark['y'])
        t = np.clip((1-distance/radius)*2, 0, 1)
        gain *= 1-t*t*(3-2*t)*mark['percent']/100
    return gain


def stages(image, ref, report, layers, marks):
    x, y, r, b = ref['roi_xyxy']
    turn = ref['quarter_turn']
    left, top, right, bottom = report['patch']
    # Work in the displayed orientation even for a rotated detector crop.
    roi = np.zeros((b-y, r-x), 'uint8')
    np.rot90(roi, turn)[top:bottom, left:right] = 1
    ys, xs = np.nonzero(roi)
    x, y = x+int(xs.min()), y+int(ys.min())
    h, w = int(np.ptp(ys))+1, int(np.ptp(xs))+1
    original = image[y:y+h, x:x+w]
    gain = strength((h, w), marks, (x,y))
    total = np.zeros((h,w,3), 'i2')
    prior = original
    for step in report['trace']:
        if step['changed']:
            total += np.rot90(layers[step['stage']], -turn)
        delta = np.rint(total*gain[...,None]).astype('i2')
        if (np.abs(delta) > np.abs(total)).any() or np.abs(total).max() > 14:
            raise ValueError('Invalid local reduction')
        frame = original.copy()
        frame[..., :3] = original[..., :3].astype('i2')+delta
        changed = int((prior != frame).any(2).sum())
        yield (x, y, w, h), step['stage'], changed, frame
        prior = frame


def render(source, ticket, key):
    if digest(ticket) != key:
        raise ValueError('Changed preview ticket')
    doc = json.loads(ticket.read_bytes())
    for path, expected in doc['files'].items():
        if digest(Path(path)) != expected:
            raise ValueError('Changed preview evidence')
    if digest(source) != doc['source']:
        raise ValueError('Changed source')
    image = cz.load(source)
    cz.save(image, 'original.png')
    ref = json.loads(Path(doc['ref']).read_bytes())
    result = Path(doc['result'])
    report = json.loads((result/'report.json').read_bytes())
    with np.load(result/'layers.npz') as layers:
        for rect, stage, changed, frame in stages(image, ref, report, layers, doc['marks']):
            if changed:
                cz.save(frame, stage+'.png')
    if doc['marks']:
        x, y, w, h = rect
        image[y:y+h, x:x+w] = frame
        cz.save(image, 'adjusted.png')


if __name__ == '__main__':
    render(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
