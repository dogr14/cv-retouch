"""M6.4.2 fallback. All detector coordinates refer to the upright preview."""
import cv2 as cv
import numpy as np
import changzhao as cz


def native_box(shape, turn, box):
    """Map half-open upright crop edges back into the original pixel grid."""
    h, w = shape[:2]
    x, y, r, b = box
    return {0: box, 1: (w-b, x, w-y, r), -1: (y, h-r, b, h-x),
            2: (w-r, h-b, w-x, h-y)}[turn]


def supported_face(f, left, right, span, box):
    x, y, w, h = box
    nose = (f[30] - [x, y]) / [w, h]
    eyes = ((left+right)*.5 - [x, y]) / [w, h]
    return (.19*w < span < .62*w and right[0]-left[0] > .78*span
            and .18 < nose[0] < .82 and .29 < nose[1] < .82
            and .20 < eyes[0] < .80 and .10 < eyes[1] < .59
            and f[30, 1] > (left[1]+right[1])*.5)


def recover(src, small, meta):
    detection = detect_face(small, meta)
    if detection is None:
        return None
    turn, x, y, w, h = detection
    im = cz.load(src)
    upright = np.rot90(im, turn)
    H, W = upright.shape[:2]
    ph, pw = np.rot90(small, turn).shape[:2]
    x, y, w, h = np.array([x,y,w,h]) * [W/pw,H/ph,W/pw,H/ph]
    cx, cy = x+w/2, y+h/2

    def window(radius, below):
        return (max(0, round(cx-radius*w)), max(0, round(cy-radius*h)),
                min(W, round(cx+radius*w)), min(H, round(cy+below*h)))

    xa, ya, xb, yb = window(1.4, 2.4)
    frame = np.ascontiguousarray(upright[ya:yb, xa:xb])
    if frame.shape[2] == 4 and not frame[..., 3].any():
        meta['retry_reason'] = 'transparent'
        return None
    (f, left, right, d), stats, ok = _pose_read(frame)
    meta.update(local_pose=stats, quarter_turn=turn, pose_method='crop')
    if not ok or stats['score'] < .60 or not supported_face(
            f, left, right, d, (x-xa, y-ya, w, h)):
        meta['retry_reason'] = 'geometry_disagreement'
        return None

    # Both parses must support skin. Neither may classify hair or accessories.
    a, b, c, e = window(.84, .94)
    roi = np.ascontiguousarray(upright[b:e, a:c])
    probabilities = []
    for patch, ox, oy in ((frame, a-xa, b-ya), (roi, 0, 0)):
        scores, names, _ = cz.segment(patch, gpu='RTX 2060', scores=True)
        if not np.isfinite(scores).all():
            meta['retry_reason'] = 'invalid_scores'
            return None
        def project(channel):
            return cz.mask(channel.clip(0,1), like=patch)[oy:oy+e-b, ox:ox+c-a]
        excluded = [names.index(k) for k in ('hair','clothes','background','accessories')]
        probabilities.append((project(scores[..., names.index('face_skin')]),
                              project(scores[..., excluded].sum(2))))
    skin = np.minimum(probabilities[0][0], probabilities[1][0])
    foreign = np.maximum(probabilities[0][1], probabilities[1][1])
    offset = np.array([xa-a, ya-b])
    points = np.rint(f + offset).astype(np.int32)
    if (points < 0).any() or (points >= [c-a, e-b]).any():
        meta['retry_reason'] = 'incomplete_face'
        return None
    uy, ux = np.indices(roi.shape[:2], dtype='f')
    axis = (right-left)/d
    center = (left+right)*.5 + offset
    side = np.abs((ux-center[0])*axis[0]+(uy-center[1])*axis[1])/d
    safe, weight = skin_weights(roi, points, d, skin, foreign, side, meta)
    area = int((weight > .35).sum())
    meta.update(usable=round(area/d**2, 4),
                scale_support=[int((p[0] > .72).sum()) for p in probabilities])
    if area < .20*d*d:
        meta['retry_reason'] = 'insufficient_consensus'
        return None
    box = native_box(im.shape, turn, (a,b,c,e))
    meta.update(roi_xyxy=list(box), retry_reason='supported')
    return im, box, d, np.rot90(safe, -turn), np.rot90(weight, -turn).copy()
