"""Face-relative, light-aware dodge and burn on the existing skin support."""
import cv2 as cv
import numpy as np


def ramp664(a, lo, hi):
    t = np.clip((a-lo)/(hi-lo), 0, 1)
    return t*t*(3-2*t)


def planes664(p, d, valid):
    """Soft guides in rolled face coordinates. Never expand the skin mask."""
    p = np.asarray(p, 'f')
    if p.shape != (68, 2) or not np.isfinite(p).all() or not np.isfinite(d) or d < 25:
        raise ValueError('Bad landmarks or eye spacing')
    eyes = np.array([p[36:42].mean(0), p[42:48].mean(0)])
    origin = eyes.mean(0)
    across = (eyes[1]-eyes[0])/d
    down = np.array([-across[1], across[0]], 'f')
    empty = np.zeros(valid.shape, 'f')
    height = (p[8]-origin)@down/d
    nose = (p[33]-origin)@down/d
    lip = (p[57]-origin)@down/d
    if not (abs(np.linalg.norm(across)-1) <= .02 and 1.05 < height < 2.5
            and .32 < nose < 1.25 and nose+.1 < lip < height-.12):
        return empty, empty.copy(), empty.copy()
    iy, ix = np.nonzero(valid)
    offsets = (np.column_stack((ix, iy)).astype('f')-origin)/d
    u, v = offsets@across, offsets@down

    def ellipse(x, y, sx, sy):
        q = ((u-x)/sx)**2 + ((v-y)/sy)**2
        return np.maximum(0, 1-q)**2

    # Follow the midline as it bends with the pose. The cheek peaks sit
    # below the lower eyelid, outside the locked nose and above the hollows.
    bridge = (p[27]-origin)@across/d
    chin = (p[8]-origin)@across/d
    center = (p[33]-origin)@across/d
    forehead = ellipse(bridge, -.53, .65, .47)
    chin_cap = ellipse(chin, lip+.41*(height-lip), .37, .58*(height-lip))
    cheek = np.zeros_like(u)
    hollow = np.zeros_like(u)
    for side, corner, jaw in ((-1, 48, 3), (1, 54, 13)):
        outer = (p[jaw]-origin)@across/d
        mouth = (p[corner]-origin)@across/d
        if not .14 < side*(outer-mouth) < 1.25:
            continue
        peak = .5*side+.35*center
        cheek = np.maximum(cheek, ellipse(peak, .69*nose, .425, .46))
        # A broad diagonal transition, kept off the actual silhouette.
        lateral = .61*outer+.39*mouth
        position = nose+.27*(lip-nose)
        q = ((u-lateral)/.41)**2+((v-position+.47*side*(u-lateral))/.54)**2
        hollow = np.maximum(hollow, np.maximum(0, 1-q)**2)
    positive = np.maximum.reduce((cheek, .68*chin_cap, .6*forehead))
    shape = empty.copy()
    shape[iy, ix] = positive-.89*hollow
    side_map = empty.copy()
    side_map[iy, ix] = np.clip((u-.35*center)/.58, -1, 1)
    regions = np.zeros_like(valid, dtype='uint8')
    regions[iy, ix] = np.where(forehead > 0, 1, np.where(chin_cap > 0, 3, 2))
    regions[shape == 0] = 0
    return shape, side_map, regions


def light_field664(luma, support, d):
    """Compute a normalized low-frequency surface without borrowing locked RGB."""
    radius = max(2, round(.09*d))
    size = (2*radius+1,)*2

    def blur(a):
        for _ in range(3):
            a = cv.blur(a, size, borderType=cv.BORDER_CONSTANT)
        return a
    mass = blur(support)
    return blur(luma*support)/np.maximum(mass, 1e-6), mass


def taper664(delta, d):
    """Bound the change in the signed plan between neighboring pixels."""
    slope = float(np.clip(68./d, .22, .9))
    kernel = np.ones((3, 3), np.uint8)
    sign = np.sign(delta)
    cap = np.abs(delta)
    across = (cv.erode(sign, kernel)*sign < 0) | (cv.dilate(sign, kernel)*sign < 0)
    cap[across] = np.minimum(cap[across], .5*slope)
    # Propagate the upper bound from locks and low-headroom pixels. Only
    # decrease existing adjustments, without extending their support.
    for _ in range(int(np.ceil(float(cap.max())/slope))):
        low = cv.erode(cap, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
        cap = np.minimum(cap, low+slope)
    return sign*cap


def detail_gain664(rgb, weight, d, core, delta):
    """Check the quantized field for texture introduced by 8-bit steps."""
    if not delta.any():
        return 0.
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    sigma = float(np.clip(.004*d, .65, 2.5))
    mass = np.maximum(cv.GaussianBlur(weight, (0, 0), sigma), 1e-6)

    def amplitude(values):
        mean = cv.GaussianBlur(values*weight, (0, 0), sigma)/mass
        return float(np.sqrt(np.mean((values[core]-mean[core])**2)))

    # Near-zero input texture makes a relative ratio unstable. Bound the
    # absolute increase to a fraction of one code on such fields.
    ceiling = max(.18, 1.05*amplitude(y))
    for gain in (1., .8, .6, .4, .2):
        trial = delta*gain
        if all(amplitude(y+np.rint(trial*s)) <= ceiling for s in (.42, .73, 1.)):
            return gain
    return 0.


def sculpt(original, base, weight, points, d, structure, spots, relief_zone):
    if (base.ndim != 3 or base.shape[2] not in (3, 4) or not weight.size
            or original.shape != base.shape or base.dtype != np.uint8 or original.dtype != np.uint8
            or relief_zone.dtype != bool or relief_zone.shape != weight.shape
            or not np.array_equal(base[..., 3:], original[..., 3:])
            or any(a.shape != base.shape[:2] or not np.isfinite(a).all() or a.min() < 0
                   or a.max() > 1 for a in (weight, structure, spots))):
        raise ValueError('Invalid skin evidence')
    rgb = base[..., :3]
    offset = rgb.astype(np.int16)-original[..., :3]
    if (np.abs(offset).max() > 14 or (offset != offset[..., :1]).any()
            or offset[weight == 0].any()):
        raise ValueError('Unverified baseline adjustment')
    skin = weight.astype('f', copy=True)
    if base.shape[2] == 4:
        skin[base[..., 3] != 255] = 0
    skin[(spots > 0) | relief_zone] = 0
    shape, side, regions = planes664(points, d, skin > 0)
    core = skin > .35
    blank = np.zeros_like(skin)
    if core.sum() < max(36, .06*d*d) or not shape.any():
        return blank, regions, dict(reason='insufficient_support_or_pose')

    # The direction estimate uses source light, with equal treatment of each
    # cheek. Exposure corrections already present in the base do not set the key.
    y, cr, cb = cv.split(cv.cvtColor(original[..., :3], cv.COLOR_RGB2YCrCb))
    y = y.astype('f')
    chroma = np.hypot(cr.astype('f')-float(np.median(cr[core])),
                      cb.astype('f')-float(np.median(cb[core])))
    color = 1-ramp664(chroma, 7, 15)
    support = skin*color*(1-ramp664(structure, .58, .98))
    surface, mass = light_field664(y, support, d)
    usable = (support > .3) & (mass > .11)
    if usable.sum() < max(24, .04*d*d):
        return blank, regions, dict(reason='weak_light_evidence')
    reference = float(np.median(surface[usable]))
    p10, p90 = np.percentile(surface[usable], [10, 90])
    samples = [surface[usable & (regions == 2) & (sign*side > .4)] for sign in (-1, 1)]
    bilateral = min(map(len, samples)) >= max(12, .008*d*d)
    difference = float(np.median(samples[1])-np.median(samples[0])) if bilateral else 0.
    if bilateral:
        reference = .5*float(np.median(samples[0])+np.median(samples[1]))
    direction = float(np.clip(difference/27, -1, 1))
    # Existing highlights reinforce dodge, existing shade reinforces burn.
    # A key-lit side suppresses burn, and vice versa. Flat scenes get less gain.
    sign = np.sign(shape)
    contrast = np.clip((surface-reference)/22, -1, 1)
    agreement = sign*(.68*contrast+.32*direction*side)
    alignment = ramp664(agreement, -.65, .38)
    strength = (.38+.62*float(ramp664(p90-p10, 3, 26)))*(1 if bilateral else .78)
    kernel = np.ones((3, 3), np.uint8)
    span = cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel)
    edge = 1-ramp664(span, 9, 23)
    interior = cv.erode(skin, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    fade = ramp664(interior, 0, .33)*ramp664(mass, .055, .28)
    fade *= ramp664(y, 36, 83)*(1-ramp664(y, 209, 239))
    # Restrict the signed correction to a single pass. Mean drift is reduced
    # by attenuating the dominant lobe, never by adding a global exposure.
    ceiling = 8*support*edge*fade
    raw = shape*alignment*strength*ceiling
    sigma = float(np.clip(.025*d, .9, 10))
    smooth = cv.GaussianBlur(raw, (0, 0), sigma, borderType=cv.BORDER_CONSTANT)
    delta = sign*np.minimum(np.abs(raw), np.maximum(0, sign*smooth)*1.12)
    previous = offset[..., 0]
    lo = np.maximum(1-rgb.min(2).astype('f'), -14-previous)
    hi = np.minimum(254-rgb.max(2).astype('f'), 14-previous)
    delta = np.clip(delta, np.minimum(lo, 0), np.maximum(hi, 0))
    delta[(rgb.min(2) == 0) | (rgb.max(2) == 255)] = 0
    delta = taper664(delta, d)
    dodge = float(np.maximum(delta, 0).sum())
    burn = float(np.maximum(-delta, 0).sum())
    budget = .38*int(core.sum())
    if dodge > burn+budget:
        delta[delta > 0] *= (burn+budget)/dodge
    elif burn > dodge+budget:
        delta[delta < 0] *= (dodge+budget)/burn
    gain = detail_gain664(rgb, skin, d, core, delta)
    delta *= gain
    stats = dict(reason='measured', bilateral=bool(bilateral), right_minus_left=round(difference, 4),
                 detail_scale=gain,
                 reference=round(reference, 4), spread=round(float(p90-p10), 4),
                 strength=round(strength, 5))
    return delta.astype('f'), regions, stats
