"""Whole-image landmarks with a single segmentation-guided retry."""
import changzhao as cz
import cv2 as cv
import numpy as np


def reliable(f, span, confidence, yaw, shape):
    h, w = shape[:2]
    return (f.shape == (68, 2) and np.isfinite(f).all()
            and np.isfinite([span, confidence, yaw]).all()
            and span >= 25 and confidence >= .5 and .16 < yaw < .84
            and (f >= 0).all() and (f < [w, h]).all())


def _pose_read(image):
    xy, scores, info = cz.landmarks(image, gpu="RTX 2060")
    f = xy[23:91].astype("f")
    left, right = f[36:42].mean(0), f[42:48].mean(0)
    span = float(np.linalg.norm(right - left))
    yaw = float(np.dot(f[30] - left, right - left) / max(1, span**2))
    score = float(np.median(scores[23:91]))
    stats = dict(eye_px=span, nose_ratio=yaw, score=score)
    stats = {k: round(v, 5) if np.isfinite(v) else None for k, v in stats.items()}
    stats["provider"] = info["provider"]
    return (f, left, right, span), stats, reliable(f, span, score, yaw, image.shape)


def locate(small, probs, names, meta):
    initial, first, ok = _pose_read(small)
    meta.update(first, pose_initial=first, pose_method="full")
    if ok:
        return initial

    def reject(reason):
        meta.update(pose_method="rejected", pose_reason=reason)
        return None

    if (first["score"] or 0) >= .5 and not .16 < (first["nose_ratio"] or 0) < .84:
        return reject("confident_profile")
    skin = probs[:, :, names.index("face_skin")]
    if not np.isfinite(skin).all():
        return reject("invalid_skin")
    h, w = small.shape[:2]
    # A connected skin island provides the retry center independently of pose.
    count, ids, stats, _ = cv.connectedComponentsWithStats((skin > .45).astype("uint8"))
    order = sorted(range(1, count), key=lambda i: -int(stats[i, cv.CC_STAT_AREA]))
    if not order or stats[order[0], cv.CC_STAT_AREA] < 12:
        return reject("no_face_island")
    if len(order) > 1 and stats[order[1], 4] >= .35 * stats[order[0], 4]:
        return reject("ambiguous_islands")
    scale = np.array([w / skin.shape[1], h / skin.shape[0]])
    x, y, bw, bh = stats[order[0], :4] * np.tile(scale, 2)
    size = max(bw, bh)
    cx, cy = x + bw / 2, y + bh / 2
    # Include shoulders for the whole-body model. No image resampling here.
    x0, y0 = max(0, int(cx - 1.55 * size)), max(0, int(cy - 1.4 * size))
    x1, y1 = min(w, int(cx + 1.55 * size)), min(h, int(cy + 2.7 * size))
    meta["pose_crop"] = [x0, y0, x1, y1]
    crop = small[y0:y1, x0:x1]
    if min(crop.shape[:2]) < 50 or (crop.shape[2] == 4 and not crop[:, :, 3].any()):
        return reject("unsupported_crop")
    (f, left, right, span), second, ok = _pose_read(crop)
    meta["pose_retry"] = second
    if not ok or second["score"] < .60:
        return reject("retry_geometry")
    origin = np.array([x0, y0], dtype="f")
    f += origin
    nose = (f[30] / scale).astype(int)
    if ids[nose[1], nose[0]] != order[0] or not .17 * size < span < .8 * size:
        return reject("retry_mismatch")
    meta.update(second, pose_method="crop")
    return f, left + origin, right + origin, span
