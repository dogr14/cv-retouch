"""Compact local deviations on skin. All detections require explicit review."""
import cv2 as cv
import numpy as np


LEVELS = {'light': .42, 'balanced': .73, 'strong': 1.}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def geometry(r):
    y, x = np.mgrid[-2*r:2*r+1, -2*r:2*r+1].astype('f')/r
    dist = np.hypot(x, y)
    return x, y, dist, (dist >= 1.42) & (dist <= 2)


def surface(rgb, geo):
    """Robust directional RGB estimate. Only the annulus provides samples."""
    x, y, _, rim = geo
    plane = np.stack((np.ones_like(x), x, y), axis=-1)
    a, b = plane[rim], rgb[rim].astype('f')
    coef = np.linalg.lstsq(a, b, rcond=None)[0]
    for _ in range(2):
        residual = np.max(np.abs(b-a@coef), axis=1)
        scale = max(1., float(np.median(residual)))
        w = np.minimum(1., 1.8*scale/np.maximum(residual, 1e-5))[:, None]
        coef = np.linalg.lstsq(a*w, b*w, rcond=None)[0]
    return plane@coef


def signals(rgb, geo):
    # Positive depth denotes darkness. R-Y and Y-B separate warm color
    # deviations from a brightness shift without transforming the output RGB.
    error = rgb.astype('f')-surface(rgb, geo)
    y = cv.cvtColor(error, cv.COLOR_RGB2GRAY)
    return -y, error[..., 0]-y, y-error[..., 2]


def evidence(rgb, geo):
    x, y, dist, rim = geo
    core = dist <= .7
    depth, red, yellow = signals(rgb, geo)
    dark, warm, gold = [float(np.median(a[core])) for a in (depth, red, yellow)]
    if (not -2 <= dark <= 20 or not 2.8 <= warm <= 14 or abs(gold) > 10
            or depth.max() > 28 or depth.min() < -16 or np.max(np.abs(red)) > 19
            or np.max(np.abs(yellow)) > 16 or np.any(rgb.max(2) >= 249)):
        return
    # For color-only marks require the redness to disappear around the
    # entire rim. A hair shadow, fold or blush gradient often fails this test.
    signal = red+.38*depth
    center = warm+.38*dark
    sectors = np.rint(np.arctan2(y, x)*4/np.pi).astype(int) % 8
    if (center < 3.3 or np.median(np.abs(signal[rim])) > .34*center
            or max(np.median(signal[rim & (sectors == i)]) for i in range(8)) > .4*center):
        return
    _, labels = cv.connectedComponents((signal >= .50*center).astype('uint8'))
    mid = len(labels)//2
    if not labels[mid, mid]:
        return
    blob = labels == labels[mid, mid]
    if (blob[core].mean() < .65 or blob.sum() < 5 or dist[blob].max() >= 1.65
            or blob.sum() > 4*core.sum()):
        return
    minor, major = np.linalg.eigvalsh(np.cov(np.nonzero(blob)))
    if minor <= 0 or major > 2.8*minor:
        return
    return dict(kind='warm_shadow' if dark >= 4 else 'redness',
                depth=round(dark, 3), red=round(warm, 3), yellow=round(gold, 3),
                score=round(center, 3))


def detect(rgb, weight, d, previous):
    check(rgb.dtype == np.uint8 and rgb.shape == (*weight.shape, 3) and weight.ndim == 2
          and weight.size and np.isfinite(weight).all() and weight.min() >= 0
          and weight.max() <= 1 and np.isfinite(d) and d >= 25, 'Invalid spot input')
    safe = np.pad((weight > .15).astype('uint8'), 1)
    clearance = cv.distanceTransform(safe, cv.DIST_C, 3)[1:-1, 1:-1]
    blocked, points = [], []
    for i, point in enumerate(previous, 1):
        x, y, r = (point[k] for k in ('x', 'y', 'radius'))
        check(type(r) is int and r >= 2 and 0 <= x < weight.shape[1] and 0 <= y < len(weight)
              and clearance[y, x] > 2*r, 'Stale spot coordinates')
        blocked.append((x, y, r))
        if not point['applied']:
            area = np.s_[y-2*r:y+2*r+1, x-2*r:x+2*r+1]
            geo = geometry(r)
            info = evidence(rgb[area], geo) if weight[area][geo[2] <= 1].min() >= .45 else None
            points.append(dict(x=x, y=y, radius=r, prior_id=i, **(info or dict(kind='prior_review'))))
    # Seed with redness relative to the local field. Restrict every sample
    # window, including the smoothing kernel, to positive skin support.
    y0 = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    warm = rgb[..., 0].astype('f')-y0
    hits = []
    for r in sorted({max(2, round(d*f)) for f in (.011, .017, .026, .038)} | {3}):
        if 4*r+1 > min(weight.shape):
            continue
        geo = geometry(r)
        kernel = np.ones((2*r+1,)*2, np.uint8)
        diff = cv.GaussianBlur(warm, (2*r+1,)*2, max(.7, .43*r))-cv.blur(warm, (4*r+1,)*2)
        diff[clearance <= 2*r] = 0
        ys, xs = np.nonzero((diff >= 2.1) & (diff == cv.dilate(diff, kernel)))
        for index in np.argsort(-diff[ys, xs], kind='stable')[:128]:
            x, y = int(xs[index]), int(ys[index])
            sl = np.s_[y-2*r:y+2*r+1, x-2*r:x+2*r+1]
            if weight[sl][geo[2] <= 1].min() < .45:
                continue
            info = evidence(rgb[sl], geo)
            if info:
                hits.append(dict(x=x, y=y, radius=r, **info))
    for point in sorted(hits, key=lambda p: -p['score']):
        x, y, r = [point[k] for k in ('x', 'y', 'radius')]
        if any(max(abs(x-u), abs(y-v)) <= 2*(r+s) for u, v, s in blocked):
            continue
        blocked.append((x, y, r))
        points.append(point)
        if len(points) >= 10:
            break
    return points


def correction(original, base, weight, point):
    """A smooth signed RGB shift, restricted to one 4r+1 neighborhood."""
    r = point['radius']
    check(type(r) is int and r >= 2 and weight.shape == (4*r+1,)*2
          and original.shape == base.shape and base.shape[:2] == weight.shape
          and base.ndim == 3 and base.shape[2] in (3, 4)
          and original.dtype == base.dtype == np.uint8 and np.isfinite(weight).all()
          and weight.min() > .15 and weight.max() <= 1
          and (base[..., 3:] == 255).all() and (original[..., 3:] == 255).all(),
          'Unsupported spot window')
    geo = geometry(r)
    dist = geo[2]
    depth, red, yellow = signals(base[..., :3], geo)
    # A smooth residual field leaves high-frequency pore variation in place.
    def low(a):
        return cv.GaussianBlur(a, (0, 0), max(.8, .38*r))
    lift = np.clip(.64*low(depth), 0, 7)
    # Separate chroma from luminance. Neutral marks retain channel differences.
    warm = np.clip(.55*low(red), 0, 4)
    gold = np.clip(.5*low(yellow), -3, 3)
    if point['kind'] == 'prior_review':
        warm[:] = gold[:] = 0
    chroma = np.stack((-warm, (.299*warm-.114*gold)/.587, gold), axis=-1)
    taper = np.maximum(0, 1-(dist/1.4)**2)**1.5 * weight
    desired = (lift[..., None]+chroma)*taper[..., None]
    before = base[..., :3].astype('f')
    desired[(before.min(2) == 0) | (before.max(2) == 255)] = 0
    offset = before-original[..., :3]
    check(np.abs(offset).max() <= 14, 'Baseline out of range')
    lo = np.minimum(0, np.maximum.reduce((1-before, -14-offset, np.full_like(offset, -4))))
    hi = np.maximum(0, np.minimum.reduce((254-before, 14-offset, np.full_like(offset, 8))))
    return np.clip(desired, lo, hi)


def render(base, plan, level):
    shift = np.rint(plan*LEVELS[level]).astype(np.int16)
    rgb = base[..., :3].astype(np.int16)+shift
    changed = np.any(shift != 0, axis=2)
    check(((rgb[changed] > 0) & (rgb[changed] < 255)).all(), 'Clipped spot')
    out = base.copy()
    out[..., :3] = rgb
    return out
