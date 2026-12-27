"""GPU YuNet at full-frame and overlapping short-side scales."""
from pathlib import Path
import hashlib
import cv2 as cv
import numpy as np
import changzhao as cz
from project_paths import MODELS
from segment_gpu import run_gpu


def face_windows(width, height):
    yield (0, 0, width, height)
    length, short = max(width, height), min(width, height)
    if length > 1.2 * short:
        count = int(np.ceil((length-short)/(.72*short))) + 1
        for start in np.linspace(0, length-short, min(6, count), dtype=int):
            yield (int(start), 0, short, short) if width > height else (0, int(start), short, short)


def decode_yunet(outputs, window, score_floor=.72):
    x0, y0, width, height = window
    scale = 640 / max(width, height)
    hits = []
    for level, stride in enumerate((8, 16, 32)):
        cls, obj, box = (outputs[level+k][0] for k in (0, 3, 6))
        scores = np.sqrt(cls[:, 0].clip(0, 1) * obj[:, 0].clip(0, 1))
        for idx in np.flatnonzero(scores >= score_floor):
            row, col = divmod(int(idx), 640 // stride)
            dx, dy, lw, lh = box[idx].astype(float)
            if not np.isfinite([dx, dy, lw, lh]).all() or max(lw, lh) > 7:
                continue
            cx, cy = (col+dx)*stride/scale, (row+dy)*stride/scale
            w, h = np.exp([lw, lh])*stride/scale
            if not (0 < cx < width and 0 < cy < height):
                continue
            x, y = max(0, round(cx-w/2)), max(0, round(cy-h/2))
            r, b = min(width, round(cx+w/2)), min(height, round(cy+h/2))
            if min(r-x, b-y) >= 12 and (r-x)*(b-y) >= .72*w*h:
                hits.append(((x+x0, y+y0, r-x, b-y), float(scores[idx])))
    if not hits:
        return []
    boxes, scores = zip(*hits)
    return [hits[int(i)] for i in np.asarray(cv.dnn.NMSBoxes(list(boxes), list(scores),
                                                             score_floor-.001, .3)).ravel()]


def detect_gpu(small, meta):
    model = (MODELS/'face_detection_yunet_2023mar.onnx').read_bytes()
    sha = hashlib.sha256(model).hexdigest()
    if sha != '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4':
        raise ValueError('Unexpected YuNet model')
    hits = []
    frames = 0
    for turn in (0, 1, -1, 2):
        upright = np.rot90(small, turn)
        H, W = upright.shape[:2]
        for window in face_windows(W, H):
            x, y, w, h = window
            scale = 640/max(w,h)
            tile = cv.resize(upright[y:y+h, x:x+w, 2::-1], (round(w*scale), round(h*scale)),
                             interpolation=cv.INTER_AREA)
            data = np.zeros((1,3,640,640), np.float32)
            data[0, :, :tile.shape[0], :tile.shape[1]] = tile.transpose(2,0,1)
            outputs, info = run_gpu(model, {'input':data}, 'RTX 2060', {}, reuse=True)
            frames += 1
            for box, score in decode_yunet(outputs, window):
                u, v, dx, dy = box
                # Ignore faces truncated at artificial tile boundaries. A whole
                # frame and overlapping views remain available for every pixel.
                if ((x and u <= x+1) or (y and v <= y+1)
                        or (x+w < W and u+dx >= x+w-1)
                        or (y+h < H and v+dy >= y+h-1)):
                    continue
                l,t,r,b = native_box(small.shape, turn, (u,v,u+dx,v+dy))
                hits.append(dict(turn=turn, box=box, score=score, scale=scale, native=(l,t,r-l,b-t)))
    meta['yunet'] = dict(sha256=sha, provider=info['provider'], windows=frames, hits=len(hits))
    return hits
