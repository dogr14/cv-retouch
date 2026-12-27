"""Conservative spot softening on supported skin. Evidence is not a diagnosis."""
import cv2 as cv
import numpy as np


def spot_correction(rgb, weight, d, meta):
    """Return a luminance lift in 8-bit levels and an evidence map, both float32.

    A slight local red shift plus a shallow, compact depression is required.
    Achromatic marks, deep shadows, paint and isolated texture are left alone.
    The caller applies the final soft skin weight exactly once.
    """
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8
            or weight.shape != rgb.shape[:2] or weight.dtype.kind != 'f'
            or not np.isfinite(d) or d <= 0 or not np.isfinite(weight).all()
            or weight.min() < 0 or weight.max() > 1):
        raise ValueError("Expected uint8 RGB, float weights in [0,1] and positive eye spacing")
    delta = np.zeros_like(weight, dtype=np.float32)
    confidence = np.zeros_like(delta)
    info = meta['spots'] = dict(method='compact_red_shadow', regions=0, pixels=0,
                                max_lift=0., radii_px=[])
    x, y, w, h = cv.boundingRect((weight > 0).astype(np.uint8))
    if min(w, h) < 9:
        return delta, confidence
    crop = np.s_[y:y+h, x:x+w]
    valid = weight[crop] > 0
    ycc = cv.cvtColor(rgb[crop], cv.COLOR_RGB2YCrCb)
    lum, cr, cb = cv.split(ycc)
    # A fully supported square around each response prevents sampling a
    # protected feature as the reference, including at the crop boundary.
    clearance = cv.distanceTransform(np.pad(valid.astype(np.uint8), 1), cv.DIST_C, 3)[1:-1,1:-1]
    sigma = max(.7, min(.004*d, 3.))
    fine = cv.GaussianBlur(lum.astype(np.float32), (0,0), sigma)
    lift = np.zeros_like(fine)
    for radius in sorted({max(3, round(.022*d)), max(5, round(.044*d))}):
        if 2*radius+1 > min(w, h):
            continue
        info['radii_px'].append(radius)
        kernel = (2*radius+1,)*2
        depth = cv.boxFilter(lum, cv.CV_32F, kernel) - fine
        # Keep the dark core of a feature connected even when its peak is too
        # strong. Filtering first would leave a ring around protected marks.
        lift = np.maximum(lift, np.where(clearance > radius, depth, 0))
    _, labels, stats, _ = cv.connectedComponentsWithStats((lift > 3.).astype(np.uint8))
    lo, hi = max(2, round(.008*d)), max(5, round(.069*d))
    for index, (a, b, width, height, area) in enumerate(stats[1:], 1):
        short, long = sorted((int(width), int(height)))
        if (short < lo or long > hi or long > 1.9*short or area < .45*width*height
                or area < 5):
            continue
        pad = max(2, round(.55*long))
        if a < pad or b < pad or a+width+pad > w or b+height+pad > h:
            continue
        sl = np.s_[b-pad:b+height+pad, a-pad:a+width+pad]
        if not valid[sl].all():
            continue
        core = labels[sl] == index
        ring = labels[sl] == 0
        if int(ring.sum()) < area:
            continue
        local_y = lum[sl]
        ref = float(np.median(local_y[ring]))
        contrast = ref - float(np.median(local_y[core]))
        if (not 5 <= contrast <= 23 or ref - float(local_y.min()) > 31
                or float(local_y.max()) - ref > 23):
            continue
        red = float(np.median(cr[sl][core])) - float(np.median(cr[sl][ring]))
        blue = float(np.median(cb[sl][core])) - float(np.median(cb[sl][ring]))
        if not (2 <= red <= 10 and abs(blue) <= 7):
            continue
        strength = min(1., contrast/10., red/4.)
        response = cv.GaussianBlur(core.astype(np.float32), (0,0), max(.7, .21*short))
        response *= strength
        conf = confidence[crop][sl]
        np.maximum(conf, response, out=conf)
        correction = delta[crop][sl]
        np.maximum(correction, response * min(6., .40*contrast), out=correction)
        info['regions'] += 1
    info.update(pixels=int(np.count_nonzero(delta)), max_lift=round(float(delta.max()), 4))
    return delta, confidence
