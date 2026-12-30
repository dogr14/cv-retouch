"""Localized skin color correction in two opponent channels, at fixed encoded luma."""
import cv2 as cv
import numpy as np


def fade665(x, low, high):
    t = np.clip((x-low)/(high-low), 0, 1)
    return t*t*(3-2*t)


def support665(original, base, weight, edge, spots, reserved, d):
    if (base.ndim != 3 or base.shape[-1] not in (3, 4) or original.shape != base.shape
            or original.dtype != np.uint8 or base.dtype != np.uint8 or not base.size
            or not np.array_equal(original[..., 3:], base[..., 3:])
            or reserved.shape != weight.shape or reserved.dtype != bool
            or not np.isfinite(d) or d < 25
            or any(a.shape != base.shape[:2] or not np.isfinite(a).all() or a.min() < 0
                   or a.max() > 1 for a in (weight, edge, spots))):
        raise ValueError('Invalid skin masks or image')
    rgb = base[..., :3]
    shift = rgb.astype('i2')-original[..., :3]
    if (np.abs(shift).max() > 14 or (shift != shift[..., :1]).any() or shift[weight <= 0].any()
            or (base.shape[2] == 4 and shift[base[..., 3] != 255].any())):
        raise ValueError('Expected a luminance-only M6.6.4 baseline')
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    ok = (weight > 0) & (spots == 0) & ~reserved & (edge < .92)
    if base.shape[-1] == 4:
        ok &= base[..., 3] == 255
    ok &= (y > 42) & (y < 235) & (rgb.min(2) > 6) & (rgb.max(2) < 249)
    ok &= np.abs(shift[..., 0]) <= 8
    # A color under a lock must not affect local averages or edge decisions.
    core = ok & (weight > .35)
    chroma = rgb[..., :2].astype('f')-rgb[..., 1:]
    if core.sum() < max(42, .035*d*d):
        return y, chroma, np.zeros_like(y)
    center = np.median(chroma[core], axis=0).astype('f')
    distance = np.linalg.norm(chroma-center, axis=2)
    ok &= distance < 23
    mass = np.where(ok, weight, 0).astype('f')
    mass *= (1-fade665(distance, 13, 23))*(1-fade665(edge, .55, .92))
    mass *= fade665(y, 42, 78)*(1-fade665(y, 207, 235))
    kernel = np.ones((3, 3), np.uint8)
    span = cv.morphologyEx(y, cv.MORPH_GRADIENT, kernel)
    interior = cv.erode(ok.astype('uint8'), kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    mass *= interior*(1-fade665(span, 10, 25))
    return y, chroma, mass


def paired665(surface, mass, radius):
    """Require the center to stand out on both sides along multiple axes."""
    diag = round(radius*2**-.5)
    plan = np.zeros((*mass.shape, 2), 'f')
    rows, cols = np.nonzero(mass > .14)
    h, w = mass.shape
    inside = (rows >= radius) & (rows < h-radius) & (cols >= radius) & (cols < w-radius)
    rows, cols = rows[inside], cols[inside]
    if not rows.size:
        return plan
    here = surface[rows, cols]
    votes = np.zeros((len(rows), 2), 'f')
    total = np.zeros((len(rows), 1), 'f')
    for dy, dx in ((0, radius), (radius, 0), (diag, diag), (diag, -diag)):
        a, b = surface[rows-dy, cols-dx], surface[rows+dy, cols+dx]
        strength = np.minimum(mass[rows-dy, cols-dx], mass[rows+dy, cols+dx])
        light = np.maximum(np.abs(a[:, 0]-here[:, 0]), np.abs(b[:, 0]-here[:, 0]))
        similarity = np.linalg.norm(a[:, 1:]-b[:, 1:], axis=1)
        trust = fade665(strength, .08, .34)*(1-fade665(light, 10, 27))
        trust *= 1-fade665(similarity, 5, 14)
        # A linear gradient or one side of a color boundary is not a peak.
        lower = here[:, 1:]-np.maximum(a[:, 1:], b[:, 1:])
        excess = np.minimum(1.65*lower, here[:, 1:]-.5*(a[:, 1:]+b[:, 1:]))
        votes += trust[:, None]*np.maximum(excess, 0)
        total += trust[:, None]
    signal = votes/np.maximum(total, 1)
    signal *= fade665(total, 1., 2.05)
    plan[rows, cols] = signal
    return plan


def islands665(amount, d):
    """Suppress tiny 8-bit islands without raising a weaker strength."""
    plan = amount.copy()
    minimum = max(6, round(.00008*d*d))
    for factor in (1., .73, .42):
        mask = (np.rint(plan.max(2)*factor) > 0).astype('uint8')
        if not mask.any():
            break
        _, labels, stats, _ = cv.connectedComponentsWithStats(mask)
        small = stats[:, cv.CC_STAT_AREA] < minimum
        small[0] = False
        # Keep the stronger levels of this patch when the weaker one
        # quantizes down to a few isolated pixels.
        isolated = small[labels]
        plan[isolated] = np.minimum(plan[isolated], .499/factor)
    return plan


def chroma665(original, base, weight, edge, spots, reserved, d):
    y, axes, support = support665(original, base, weight, edge, spots, reserved, d)
    blank = np.zeros_like(axes)
    n = int((support > .35).sum())
    if n < max(36, .025*d*d):
        return blank, dict(reason='insufficient_support', samples=n)

    sigma = float(np.clip(.009*d, .9, 10.))
    def smooth(a):
        return cv.GaussianBlur(a, (0, 0), sigma, borderType=cv.BORDER_CONSTANT)
    mass = smooth(support)
    signal = np.dstack((y, axes))
    surface = smooth(signal*support[..., None])/np.maximum(mass[..., None], 1e-5)
    # Narrow slivers of valid skin cannot support a wide comparison. Both
    # scales still require opposing samples, and their effects do not add.
    radii = [max(3, round(.046*d)), max(5, round(.087*d))]
    peaks = np.maximum(*(paired665(surface, mass, r) for r in radii))
    # Reject single-pixel noise, texture and chroma edges inconsistent with
    # the local plateau. Reduce R-G for red patches and G-B for yellow ones.
    coherent = 1-fade665(np.linalg.norm(axes-surface[..., 1:], axis=2), 3, 9)
    fade = support*fade665(mass, .14, .52)*coherent
    amount = .72*np.maximum(0, peaks-.88)*fade[..., None]
    amount = np.minimum(amount, np.maximum(axes, 0)*.65)
    amount = np.minimum(amount, np.array([6., 4.], 'f'))
    # Feather inward only. Avoid changing broad gradients and unsupported pixels.
    amount = np.minimum(amount, 1.18*smooth(amount))
    # Limit the mean color displacement even if many patches are detected.
    budget = .28*n
    gain = min(1., budget/max(1., float(amount.sum())))
    plan = islands665((amount*gain).astype('f'), d)
    return plan, dict(reason='measured' if plan.max() > .5 else 'no_clear_peak',
                      samples=n, radii=radii, gain=round(gain, 6), sigma=round(sigma, 4))


def shift665(plan, strength):
    if (plan.ndim != 3 or plan.shape[-1] != 2 or not np.isfinite(plan).all()
            or (plan < 0).any() or (plan > (6, 4)).any() or not 0 < strength <= 1):
        raise ValueError('Invalid color plan')
    red, yellow = cv.split(np.rint(plan*strength).astype('i2'))
    # Integer opponent differences are ordered across strengths. Choose the
    # common channel offset that minimizes |.299 dR + .587 dG + .114 dB|.
    g = np.rint((299*red-114*yellow)/1000).astype('i2')
    return np.dstack((g-red, g, g+yellow))
