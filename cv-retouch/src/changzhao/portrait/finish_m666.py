"""M6.6.6. Smooth the light field, keep the pixels' fine structure intact."""
import cv2 as cv
import numpy as np

LEVELS666 = {'light': .38, 'balanced': .70, 'editorial': 1.}


def ramp666(x, lo, hi):
    t = np.clip((x-lo)/(hi-lo), 0, 1)
    return t*t*(3-2*t)


def frame666(p, d):
    if (p.shape != (68, 2) or not np.isfinite(p).all() or not np.isfinite(d) or d < 25):
        raise ValueError('Bad face geometry')
    eyes = np.array([p[36:42].mean(0), p[42:48].mean(0)])
    axis = (eyes[1]-eyes[0])/d
    down = np.array([-axis[1], axis[0]])
    if abs(np.linalg.norm(axis)-1) > .025 or not 1.05 < (p[8]-eyes.mean(0))@down/d < 2.5:
        raise ValueError('Unreliable face axes')
    return axis, down


def neck_zone666(shape, points, d):
    """A conservative submental window in the upright face ROI."""
    axis, down = frame666(points, d)
    chin = points[8]
    rows, cols = np.ogrid[:shape[0], :shape[1]]
    dx = (cols.astype('f')-float(chin[0]))/d
    dy = (rows.astype('f')-float(chin[1]))/d
    u = dx*float(axis[0])+dy*float(axis[1])
    v = dx*float(down[0])+dy*float(down[1])
    return ((u/.50)**2+((v-.45)/.37)**2 < 1) & (dy > .04)


def neck_mask666(roi, p, d, other, scores):
    if (scores.shape != (*roi.shape[:2], 2) or not np.isfinite(scores).all()
            or scores.min() < 0 or scores.max() > 1 or other.shape != roi.shape[:2]
            or other.dtype != bool):
        raise ValueError('Bad neck evidence')
    ok = neck_zone666(other.shape, p, d) & ~other & (scores.min(2) >= .86)
    ok &= (roi[..., 3:] == 255).all(2)
    rgb = roi[..., :3]
    y = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY)
    ok &= (y >= 57) & (y < 226) & (rgb.min(2) > 8) & (rgb.max(2) < 249)
    kernel = np.ones((3, 3), np.uint8)
    ok = cv.erode(ok.astype('uint8'), kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    ok[cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel) > 21] = 0
    _, labels, stats, _ = cv.connectedComponentsWithStats(ok)
    valid = np.where((stats[:, 4] >= max(48, .045*d*d)) &
                     (stats[:, 2] >= .24*d) & (stats[:, 3] >= .13*d))[0]
    valid = valid[valid != 0]
    return labels == valid[stats[valid, 4].argmax()] if valid.size else np.zeros_like(other)


def neck_match666(face, neck, d):
    """Compare median chroma in the overlapping light range of two skin samples."""
    zero = np.zeros(2, 'f')
    info = dict(samples=len(neck), face_samples=len(face))
    def skip(reason):
        return zero, dict(info, reason=reason)
    minimum = max(36, int(.025*d*d))
    if len(neck) < minimum or len(face) < minimum:
        return skip('insufficient_skin')
    def measure(a):
        rgb = a[:, :3].astype('f')
        luma = rgb @ np.array([.299, .587, .114], 'f')
        return luma, rgb[:, :2]-rgb[:, 1:]
    fy, fc = measure(face)
    ny, nc = measure(neck)
    offset = float(np.median(ny)-np.median(fy))
    info['neck_minus_face_y'] = round(offset, 3)
    if abs(offset) > 50:
        return skip('different_light')
    # Match within the same narrow exposure band. The center is restricted
    # to the intersection of the two trimmed ranges with a small allowance.
    low = max(np.percentile(fy, 10), np.percentile(ny, 10))
    high = min(np.percentile(fy, 90), np.percentile(ny, 90))
    if low > high+12:
        return skip('no_overlap')
    center = (low+high)*.5
    a, b = np.abs(fy-center) <= 12, np.abs(ny-center) <= 12
    if min(a.sum(), b.sum()) < minimum or abs(np.median(fy[a])-np.median(ny[b])) > 13:
        return skip('unstable_overlap')
    left, right = np.median(fc[a], 0), np.median(nc[b], 0)
    gap = right-left
    info.update(gap=[round(float(x), 3) for x in gap], band_center=round(float(center), 3),
                matched_face=int(a.sum()), matched_neck=int(b.sum()))
    spread = max(float(np.percentile(np.linalg.norm(v-m, axis=1), 85))
                 for v, m in ((fc[a], left), (nc[b], right)))
    if spread > 11 or np.linalg.norm(gap) > 18:
        return skip('mixed_color')
    if np.max(np.abs(gap)) < 3:
        return skip('already_close')
    target = np.clip(.23*gap, -2, 2).astype('f')
    return target, dict(info, reason='matched')


def skin666(original, base, w, edge, spots, reserved):
    if (base.ndim != 3 or base.shape[-1] not in (3, 4) or original.shape != base.shape
            or not w.size or base.dtype != np.uint8 or original.dtype != np.uint8
            or not np.array_equal(original[..., 3:], base[..., 3:])
            or reserved.shape != w.shape or reserved.dtype != bool
            or any(a.shape != base.shape[:2] or not np.isfinite(a).all()
                   or a.min() < 0 or a.max() > 1 for a in (w, edge, spots))):
        raise ValueError('Invalid skin evidence')
    rgb = base[..., :3]
    change = rgb.astype('i2')-original[..., :3]
    if (np.abs(change).max() > 14 or change[w == 0].any()
            or change[(base[..., 3:] != 255).any(2)].any()):
        raise ValueError('Unverified upstream portrait')
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    valid = (w > 0) & ~reserved & (edge < .98) & (spots == 0) & (base[..., 3:] == 255).all(2)
    valid &= (y > 36) & (y < 239) & (rgb.max(2) < 254) & (rgb.min(2) > 1)
    core = valid & (w > .35)
    if not core.any():
        return y, np.zeros_like(y), change
    axes = rgb[..., :2].astype('f')-rgb[..., 1:]
    dist = np.linalg.norm(axes-np.median(axes[core], axis=0), axis=2)
    valid &= dist < 25
    kernel = np.ones((3, 3), np.uint8)
    interior = cv.erode(valid.astype('uint8'), kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    span = cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel)
    support = w.astype('f')*interior*(1-ramp666(span, 11, 27))*(1-ramp666(dist, 13, 25))
    support *= 1-ramp666(edge, .65, .98)
    return y, support, change


def finish666(base, y, support, previous, d, target):
    if (not np.isfinite(d) or d < 25 or target.shape != (2,) or
            not np.isfinite(target).all() or np.abs(target).max() > 2):
        raise ValueError('Invalid finish parameters')
    core = support > .35
    count = int(core.sum())
    blank = np.zeros((*core.shape, 3), 'f')
    if count < max(36, .032*d*d):
        return blank, dict(reason='insufficient_skin', core=count)
    # A normalized surface prevents colors below a hard lock from bleeding
    # into the light estimate. Only the correction field is smoothed.
    def blur(a, relative):
        radius = max(1, round(relative*d))
        for _ in range(3):
            a = cv.blur(a, (2*radius+1,)*2, borderType=cv.BORDER_CONSTANT)
        return a
    mass = blur(support, .052)
    light = blur(y*support, .052)/np.maximum(mass, 1e-6)
    low, mid, high = np.percentile(light[core], (12, 50, 88)).astype('f')
    relative = ramp666(light, mid-max(10., mid-low), mid+max(10., high-mid))
    # Prefer existing soft highlights. Shadow and white shoulders depend on
    # actual brightness, so neither a dark complexion nor a white specular
    # is pulled to a fixed skin tone.
    lift = (5.8+4.2*relative)*ramp666(light, 44, 132)*(1-ramp666(light, 183, 236))
    lift *= ramp666(y, 36, 82)*(1-ramp666(y, 205, 239))
    blend = support*ramp666(mass, .06, .33)
    smooth = blur(blend, .018)
    # Box-filter cancellation can leave tiny negative residues near empty
    # windows. Clamp before the minimum so zero support remains exact.
    blend = np.minimum(blend, 1.10*np.maximum(smooth, 0))
    desired = lift*blend
    room = np.minimum(254.-base[..., :3].max(2).astype('f'), 14.-previous.max(2))
    # Set aside room for a conservative chroma shift, only where it is used.
    headroom = np.where(room >= 6, room-3, room) if target.any() else room
    cap = np.minimum(desired, np.maximum(headroom, 0)).astype('f')
    slope = float(np.clip(78./d, .32, 1.18))
    kernel = np.ones((3, 3), np.uint8)
    for _ in range(int(np.ceil(float(cap.max())/slope))):
        cap = np.minimum(cap, cv.erode(cap, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)+slope)
    tint = np.minimum(blend, cap*.23)
    tint[room < 6] = 0
    plan = np.dstack((cap, tint[..., None]*target)).astype('f')
    gain = detail_gain666(y, support, plan, d)
    plan *= gain
    return plan, dict(reason='measured', core=count, slope=round(slope, 6),
                      detail_gain=gain,
                      light=[round(float(t), 3) for t in (low, mid, high)])


def steps666(plan, strength):
    if (plan.ndim != 3 or plan.shape[2] != 3 or not np.isfinite(plan).all()
            or (plan[..., 0] < 0).any() or (np.abs(plan) > (10.001, 2., 2.)).any()
            or not 0 < strength <= 1):
        raise ValueError('Invalid light or color plan')
    lift, rg, gb = cv.split(np.rint(plan*strength).astype('i2'))
    green = lift-np.rint((299*rg-114*gb)/1000).astype('i2')
    return np.dstack((green+rg, green, green-gb))


def fine666(y, support, d):
    sigma = float(np.clip(.004*d, .65, 2.5))
    def blur(a):
        return cv.GaussianBlur(a, (0, 0), sigma)
    core = support > .35
    mean = blur(y*support)/np.maximum(blur(support), 1e-6)
    return float(np.sqrt(np.mean((y[core]-mean[core])**2))) if core.any() else 0.


def detail_gain666(y, support, plan, d):
    """Check the actual 8-bit steps, including chroma rounding, at all levels."""
    initial = fine666(y, support, d)
    tolerance = max(.07, .08*initial)
    # On nearly featureless skin an 8-bit boundary has a measurable cost
    # even with a smooth continuous field. Cap the absolute amplitude too.
    ceiling = max(.16, initial+tolerance)
    for gain in (1., .85, .70, .55, .4, .25):
        for strength in LEVELS666.values():
            delta = steps666(plan*gain, strength).astype('f')
            actual = cv.cvtColor(delta, cv.COLOR_RGB2GRAY)
            if not initial-tolerance <= fine666(y+actual, support, d) <= ceiling:
                break
        else:
            return gain
    return 0.
