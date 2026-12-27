"""Opt-in lighting relief on protected M6.6.1 balanced skin, in native pixels."""
import cv2 as cv
import numpy as np


STRENGTHS = {'light': .42, 'balanced': .73, 'strong': 1.}


def ramp(x, lo, hi):
    t = np.clip((x-lo)/(hi-lo), 0, 1)
    return t*t*(3-2*t)


def guides(points, d, support):
    """Separate the lower lid roll and the crease axis from editable cheeks."""
    p = np.asarray(points, dtype='f')
    if p.shape != (68, 2) or not np.isfinite(p).all() or not np.isfinite(d) or d < 25:
        raise ValueError('Invalid landmarks or scale')
    eyes = np.stack((p[36:42].mean(0), p[42:48].mean(0)))
    across = eyes[1]-eyes[0]
    length = np.linalg.norm(across)
    under, fold = (np.zeros(support.shape, 'f') for _ in range(2))
    if abs(length-d) > .02*d:
        return under, fold
    across /= length
    down = np.array([-across[1], across[0]], dtype='f')
    if (p[8]-eyes.mean(0))@down < .55*d:
        return under, fold
    iy, ix = np.nonzero(support)
    loc = np.column_stack((ix, iy)).astype('f')
    for eye, j, wing, lip, sign in ((eyes[0], 36, p[31], p[48], -1),
                                    (eyes[1], 42, p[35], p[54], 1)):
        lid = p[j+4:j+6].mean(0)
        width = (p[j+3]-p[j])@across/d
        if .16 < width < .8 and -.015 < (lid-eye)@down/d < .2:
            # The inner tear trough slopes slightly down toward the nose.
            offset = (loc-lid)/d
            outward = (offset@across)*sign
            low = offset@down
            radius = ((outward+.015)/.34)**2 + ((low-.215+.13*outward)/.19)**2
            zone = (1-ramp(radius, .06, 1.))*ramp(low, .105, .17)
            under[iy, ix] = np.maximum(under[iy, ix], zone)
        axis = lip-wing
        span = np.linalg.norm(axis)
        if not (.17*d < span < .95*d and axis@down > .13*d and
                (wing-eyes.mean(0))@down > .18*d):
            continue
        axis /= span
        normal = np.array([axis[1], -axis[0]], dtype='f')*sign
        along = (loc-wing)@axis/span
        side = (loc-wing)@normal/d
        # Leave a gap along the central crease and stop short of the lip corner.
        width = .135+.035*np.clip(along, 0, 1)
        zone = ramp(along, .02, .27)*(1-ramp(along, .8, 1.07))
        zone *= ramp(side, .035, .095)*(1-ramp(side, width, width+.13))
        fold[iy, ix] = np.maximum(fold[iy, ix], zone)
    # Assign each sample to one region so separate runs agree with combined mode.
    fold[under >= fold] = 0
    under[fold > 0] = 0
    return under, fold


def depression(y, skin, d, active):
    """Subtract the local light plane fitted to valid samples at two scales."""
    iy, ix = np.nonzero(active)
    result = np.zeros(skin.shape, 'f')
    if not len(ix):
        return result
    # Normalized coordinates keep covariance calculations well conditioned.
    yy, xx = np.ogrid[:skin.shape[0], :skin.shape[1]]
    xx = (xx.astype('f')-skin.shape[1]/2)/d
    yy = (yy.astype('f')-skin.shape[0]/2)/d

    def average(field, radius):
        k = 2*max(1, round(radius*d))+1
        for _ in range(3):
            field = cv.blur(field, (k, k), borderType=cv.BORDER_CONSTANT)
        return field[iy, ix]

    def fit(radius):
        mass = average(skin, radius)

        def mean(field):
            return average(skin*field, radius)/np.maximum(mass, 1e-6)
        u, v, z = mean(xx), mean(yy), mean(y)
        a, c, b = mean(xx*xx)-u*u, mean(yy*yy)-v*v, mean(xx*yy)-u*v
        det = a*c-b*b
        f, g = mean(xx*y)-u*z, mean(yy*y)-v*z
        dx = (c*f-b*g)/np.maximum(det, 1e-12)
        dy = (a*g-b*f)/np.maximum(det, 1e-12)
        tilt = dx*(xx[0, ix]-u)+dy*(yy[iy, 0]-v)
        if radius > .1:
            # Under an eye the valid neighbors are often mostly below it.
            # Dampen one-sided extrapolation only when the broad fit is poor.
            unexplained = np.sqrt(np.maximum(0, mean(y*y)-z*z-dx*f-dy*g))
            tilt -= .6*np.clip(tilt, -unexplained, unexplained)
        at_center = z+tilt
        confidence = ramp(mass, .035, .19)*ramp(det/radius**4, .006, .07)
        return at_center, confidence, np.hypot(dx, dy)

    fine, near, _ = fit(.027)
    broad, far, slope = fit(.165)
    depth = broad-fine
    confidence = near*far*(1-ramp(slope, 135, 260))
    value = np.clip((depth-.55)*.78, 0, 7)*(1-ramp(depth, 18, 33))
    result[iy, ix] = value*confidence
    return result


def relief(original, base, weight, p, d, structure, confidence, region='both'):
    if (region not in ('both', 'eyes', 'folds') or original.shape != base.shape
            or base.ndim != 3 or base.shape[2] not in (3, 4)
            or base.dtype != np.uint8 or original.dtype != np.uint8
            or any(a.shape != base.shape[:2] or not np.isfinite(a).all()
                   or a.min() < 0 or a.max() > 1 for a in (weight, structure, confidence))
            or not np.array_equal(original[..., 3:], base[..., 3:])):
        raise ValueError('Invalid baseline or evidence')
    rgb = base[..., :3]
    previous = rgb.astype(np.int16)-original[..., :3]
    if (np.abs(previous).max() > 14 or (previous != previous[..., :1]).any()
            or previous[weight <= 0].any()):
        raise ValueError('Invalid balanced correction')
    skin = weight.astype('f', copy=True)
    if base.shape[2] == 4:
        skin[base[..., 3] != 255] = 0
    skin[confidence > 0] = 0
    # Taper the response on colored eye shadow or blush even if it was
    # classified as skin. Estimate color from this subject's editable core.
    core = skin > .35
    if not core.any():
        return tuple(np.zeros_like(skin) for _ in range(3))
    _, cr, cb = cv.split(cv.cvtColor(rgb, cv.COLOR_RGB2YCrCb))
    chroma = np.hypot(cr.astype('f')-float(np.median(cr[core])),
                      cb.astype('f')-float(np.median(cb[core])))
    chroma_gate = 1-ramp(chroma, 7, 15)
    eye, fold = guides(p, d, skin > 0)
    if region == 'eyes':
        fold.fill(0)
    if region == 'folds':
        eye.fill(0)
    guide = np.maximum(eye, .88*fold)
    y = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY).astype('f')
    kernel = np.ones((3, 3), np.uint8)
    local = cv.erode(skin, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    contrast = cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel)
    guard = ramp(local, 0, .3)*(1-ramp(contrast, 8, 22))*(1-ramp(structure, .55, .99))
    guard *= ramp(y, 28, 65)*(1-ramp(y, 215, 240))*chroma_gate
    support = (guide > 0) & (guard > 0)
    depth = depression(y-128, skin*chroma_gate, d, support)
    # Smooth the two increments independently. Switching off one region
    # must not affect a pixel in the other, even near their common border.
    lift = np.zeros_like(skin)
    for zone in (eye, .88*fold):
        increment = depth*zone*guard*skin
        soft = cv.GaussianBlur(increment, (0, 0), float(np.clip(.012*d, .7, 4)))
        lift += np.minimum(increment, 1.1*soft)
    # Keep the feather inside the existing protection and the total headroom.
    limit = np.minimum(254-rgb.max(2).astype('f'), 14-previous[..., 0])
    limit[rgb.min(2) == 0] = 0
    return np.minimum(lift, np.maximum(0, limit)).astype('f'), eye, fold
