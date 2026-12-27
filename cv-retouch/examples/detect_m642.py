"""YuNet proposals in preview coordinates. Downstream pose and skin checks are mandatory."""
import hashlib
import cv2 as cv
import numpy as np


def _native_box(turn, box, shape):
    """Invert a half-open rectangle from np.rot90 without pixel-centre offsets."""
    h, w = shape[:2]
    x, y, dx, dy = box
    if turn == 1:
        return w-y-dy, x, dy, dx
    if turn == -1:
        return y, h-x-dx, dy, dx
    if turn == 2:
        return w-x-dx, h-y-dy, dx, dy
    return box


def _face_iou(a, b):
    x, y, w, h = a
    u, v, p, q = b
    overlap = max(0, min(x+w, u+p)-max(x, u))*max(0, min(y+h, v+q)-max(y, v))
    return overlap/(w*h+p*q-overlap)


def _choose_face(hits, log):
    log["hits"] = len(hits)
    if not hits:
        log["reason"] = "no_detection"
        return None
    top = max(hits, key=lambda hit: hit["score"])
    log["best"] = top
    if any(_face_iou(top["native"], hit["native"]) < .42 for hit in hits):
        log["reason"] = "ambiguous_faces"
        return None
    if top["score"] < .80 or min(top["box"][2:]) < 32:
        log["reason"] = "weak_or_small"
        return None
    log["reason"] = "proposal"
    return (top["turn"], *top["box"])


def detect_face(small, meta):
    from project_paths import MODELS
    model = MODELS / "face_detection_yunet_2023mar.onnx"
    sha = hashlib.sha256(model.read_bytes()).hexdigest()
    if sha != "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4":
        raise ValueError("YuNet checksum mismatch")
    log = meta["detector"] = dict(model=model.name, sha256=sha, scales=[.625, 1.0])
    detector = cv.FaceDetectorYN_create(str(model), "", (320, 320), .72, .3, 500)
    bgr = cv.cvtColor(small[:, :, :3], cv.COLOR_RGB2BGR)
    hits = []
    for turn in (0, 1, -1, 2):
        upright = np.ascontiguousarray(np.rot90(bgr, turn))
        h, w = upright.shape[:2]
        for scale in log["scales"]:
            width, height = max(1, round(w*scale)), max(1, round(h*scale))
            frame = cv.resize(upright, (width, height), interpolation=cv.INTER_AREA)
            detector.setInputSize((width, height))
            _, faces = detector.detect(frame)
            if faces is None:
                continue
            for face in faces:
                if not np.isfinite(face).all():
                    continue
                x, y, dx, dy = face[:4].astype(float)
                left, top = max(0, round(x*w/width)), max(0, round(y*h/height))
                right, bottom = min(w, round((x+dx)*w/width)), min(h, round((y+dy)*h/height))
                if left >= right or top >= bottom:
                    continue
                box = (left, top, right-left, bottom-top)
                hits.append(dict(turn=turn, box=box, score=float(face[-1]), scale=scale,
                                 native=_native_box(turn, box, small.shape)))
    return _choose_face(hits, log)
