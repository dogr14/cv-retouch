"""M6.4.1 face-only exclusion stages, with an optional cool-light retry."""
import cv2 as cv
import numpy as np


def skin_weights(roi, P, d, skin, foreign, side, meta):
    """Return a binary allowed region and float weights. d is interocular pixels."""
    areas = meta['areas'] = {}
    meta['color_mode'] = 'baseline'

    def trace(name, mask):
        areas[name] = int(np.count_nonzero(mask))
        return mask

    def hull(points):
        canvas = np.zeros(roi.shape[:2], np.uint8)
        cv.fillConvexPoly(canvas, cv.convexHull(points), 1)
        return canvas

    def dist(mask):
        return cv.distanceTransform(mask.astype(np.uint8), cv.DIST_L2, 5)

    face = hull(np.vstack([P[1:16], P[17:27]]))
    protect = np.zeros_like(face)
    for i, j in [(17, 22), (22, 27), (36, 42), (42, 48), (48, 68), (31, 36)]:
        protect |= hull(P[i:j])
    # On recovered faces the pose is less certain near nostrils and lip corners.
    recovered = meta.get('quarter_turn') or meta.get('pose_method') == 'crop' or 'first_pass' in meta
    if recovered:
        protect |= hull(P[27:36])
    base = trace('face', dist(face) > .10*d)
    base = trace('features', base & (dist(1-protect) > (.22 if recovered else .125)*d))
    base = trace('skin', base & (skin > .72))
    base = trace('foreign', base & (dist(foreign < .18) > .025*d))
    if roi.shape[2] == 4:
        base &= roi[:, :, 3] == 255
    trace('opaque', base)
    rgb = roi[:, :, :3]
    red, green, blue = cv.split(rgb.astype(np.float32))
    rg, bg = red-green, blue-green
    gray = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY).astype(np.float32)
    ridge = gray-cv.GaussianBlur(gray, (0, 0), max(1, d*.012))
    bright = (green > 60) & (red < 252)

    def finish(mask, prefix):
        mask = trace(prefix+'side', mask & (side < .895))
        weight = np.clip(dist(mask)/(.115*d), 0, 1)*np.clip((skin-.64)/.24, 0, 1)
        weight *= np.clip((.895-side)/.17, 0, 1)
        _, labels, stats, _ = cv.connectedComponentsWithStats(mask.astype(np.uint8))
        keep = stats[:, cv.CC_STAT_AREA] >= .01*d*d
        keep[0] = False
        mask = trace(prefix+'components', mask & keep[labels])
        weight[~mask] = 0
        trace(prefix+'usable', weight > .35)
        return mask, weight

    hair = (rg < 10) | ((ridge > 7) & (rg < 30))
    safe = trace('hair', base & (dist(~hair) > .017*d))
    safe = trace('color', safe & (rg < 86) & (bg < 19))
    safe, weight = finish(trace('light', safe & bright), '')
    if areas['usable'] >= .20*d*d:
        return safe, weight

    # Require central, high-confidence skin and coherent local chroma.
    core = base & (skin > .90) & (foreign < .07) & (side < .78)
    core &= bright & (red < 236) & (blue < 240) & (np.abs(ridge) < 6)
    trace('cool_core', core)
    if areas['cool_core'] < max(32, .30*d*d):
        return safe, weight
    r0, b0 = float(np.median(rg[core])), float(np.median(bg[core]))
    meta['core_chroma'] = [r0, b0]
    if not (5 <= r0 < 55 and -12 <= b0 <= 32 and (r0 < 14 or b0 >= 12)):
        return safe, weight
    fibers = (rg < max(5, r0-10)) | (np.abs(ridge) >= 6) | (red >= 236) | (blue >= 240)
    cool = trace('cool_hair', core & (dist(~fibers) > max(1, .025*d)))
    cool = trace('cool_color', cool & (np.abs(rg-r0) <= 10) & (np.abs(bg-b0) <= 10))
    retry = finish(cool, 'cool_')
    if areas['cool_usable'] >= .20*d*d:
        meta['color_mode'] = 'cool'
        return retry
    return safe, weight
