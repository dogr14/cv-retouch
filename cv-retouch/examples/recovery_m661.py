"""Restore some M6.6 shadow relief away from fine edges on small faces."""
import cv2 as cv
import numpy as np


def recovery_weight(rgb, weight, d, confidence):
    """Use native contrast to distinguish a quiet shoulder from an edge core."""
    if d >= 160:
        return np.zeros_like(weight)
    kernel = np.ones((3, 3), np.uint8)
    support = cv.erode(weight, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    y, cr, cb = cv.split(cv.cvtColor(rgb, cv.COLOR_RGB2YCrCb))

    def span(channel):
        return cv.morphologyEx(channel, cv.MORPH_GRADIENT, kernel).astype('f')

    # Two soft transitions retain weak gradients, but reject abrupt luma or
    # chroma changes at native scale. Require an entirely editable neighborhood.
    quiet = (1-_ramp66(span(y), 5., 14.))*(1-_ramp66(np.maximum(span(cr), span(cb)), 3., 10.))
    quiet *= _ramp66(support, .08, .45)
    quiet *= 1-_ramp66(y.astype('f'), 220., 245.)
    quiet[cv.dilate(confidence, kernel) > 0] = 0
    # Taper near boundaries without letting blur leak back onto a locked edge.
    soft = cv.GaussianBlur(quiet, (0, 0), .8, borderType=cv.BORDER_CONSTANT)
    scale = 1-float(_ramp66(d, 85., 160.))
    return np.minimum(quiet, soft)*scale


def _detail_scale661(rgb, weight, d, old, increment):
    """Reject gains that add fine contrast after rounding at any level."""
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    sigma = float(np.clip(.004*d, .65, 2.5))
    core = weight > .35
    denom = np.maximum(cv.GaussianBlur(weight, (0, 0), sigma), 1e-6)

    def rms(a):
        residual = a-cv.GaussianBlur(a*weight, (0, 0), sigma)/denom
        return float(np.sqrt(np.mean(residual[core]**2)))

    original = rms(y)
    limits = {s: max(original, rms(y+np.rint(old*s))) for s in STRENGTHS.values()}
    for gain in (1., .75, .5, .25):
        candidate = old+gain*increment
        if all(rms(y+np.rint(candidate*s)) <= ceiling+1e-6 for s, ceiling in limits.items()):
            return gain
    return 0.


def recover_shadows(rgb, weight, d, fields, meta):
    old, base = fields['peak'], fields['baseline_peak']
    if (old.shape != weight.shape or base.shape != weight.shape or not np.isfinite(d)
            or d < 25 or not np.isfinite(old).all() or not np.isfinite(base).all()
            or np.abs(base).max() > 14 or base[weight <= 0].any()
            or (old*base < 0).any() or (np.abs(old) > np.abs(base)).any()):
        raise ValueError('Inconsistent skin plans')
    # Only restore a missing positive shift. Smooth, unattenuated areas already
    # have zero deficit. Cap the additional lift to avoid a visible relief step.
    delta = np.clip(base-old, 0, 2.5)
    alpha = recovery_weight(rgb, weight, d, fields['confidence'])
    # Smooth only the increment, never the photo. Reapply the local ceiling
    # after smoothing so a weak mask or a strand cannot inherit a neighbor's lift.
    spread = cv.GaussianBlur(alpha*delta, (0, 0), 1., borderType=cv.BORDER_CONSTANT)
    increment = np.minimum(spread, delta*np.minimum(2*alpha, 1))
    gain = _detail_scale661(rgb, weight, d, old, increment) if increment.any() else 0.
    peak = np.minimum(old+gain*increment, np.maximum(old, base))
    fields['protected_peak'] = old
    fields['recovery'] = peak-old
    fields['peak'] = peak
    meta['recovery'] = dict(detail_scale=gain, pixels=int((peak > old).sum()),
                            max_lift=float((peak-old).max()))
