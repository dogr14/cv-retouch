"""M6.6 attenuates the M6.5.1 correction near coherent luminance and color edges."""
import cv2 as cv
import numpy as np


def _ramp66(value, start, end):
    t = np.clip((value-start)/(end-start), 0, 1)
    return t*t*(3-2*t)


def _structure_scale66(channels, weight, sigma):
    """Structure tensor on normalized skin samples, in 8-bit units per scale."""
    def blur(x, radius):
        return cv.GaussianBlur(x, (0, 0), radius, borderType=cv.BORDER_CONSTANT)

    support = blur(weight, sigma)
    # Only differentiate where all nine taps have enough valid neighbors.
    valid = cv.erode(support, np.ones((3, 3), np.uint8),
                     borderType=cv.BORDER_CONSTANT, borderValue=0)
    valid = weight * _ramp66(valid, .08, .35)
    denominator = np.maximum(support, 1e-6)
    xx, xy, yy = (np.zeros_like(weight) for _ in range(3))
    for channel in channels:
        plane = blur(channel*weight, sigma)/denominator
        gx = cv.Scharr(plane, cv.CV_32F, 1, 0, scale=sigma/32)
        gy = cv.Scharr(plane, cv.CV_32F, 0, 1, scale=sigma/32)
        xx += gx*gx
        xy += gx*gy
        yy += gy*gy

    # Opposite sides of a strand have opposite gradients but the same axis.
    radius = 1.65*sigma
    mass = blur(valid, radius)
    xx, xy, yy = (blur(a*valid, radius) for a in (xx, xy, yy))
    trace = xx+yy
    coherence = np.hypot(xx-yy, 2*xy)/np.maximum(trace, 1e-6)
    contrast = np.sqrt(trace/np.maximum(mass, 1e-6))
    return (_ramp66(coherence, .42, .88) * _ramp66(contrast, 1.35, 4.5)
            * _ramp66(mass, .08, .37))


def protect_structure(rgb, weight, d, fields, meta):
    peak = fields['peak']
    if (rgb.dtype != np.uint8 or rgb.shape != (*weight.shape, 3) or weight.ndim != 2
            or weight.dtype != np.float32 or not np.isfinite(weight).all()
            or weight.min() < 0 or weight.max() > 1 or not (weight > .35).any()
            or not np.isfinite(d) or d < 25 or peak.shape != weight.shape
            or peak.dtype != np.float32 or not np.isfinite(peak).all()
            or np.abs(peak).max() > 14 or peak[weight == 0].any()):
        raise ValueError('Invalid M6.5.1 correction or mask')
    # Chroma contributes less than luminance, but can identify an isoluminant
    # makeup boundary. Never let protected RGB enter the smoothed estimates.
    y, cr, cb = cv.split(cv.cvtColor(rgb.astype('f')/255, cv.COLOR_RGB2YCrCb))
    channels = (y*255, (cr-.5)*153, (cb-.5)*153)
    scales = (float(np.clip(.0035*d, .7, 2.5)), float(np.clip(.012*d, 1.45, 7.5)))
    edge = np.maximum(*(_structure_scale66(channels, weight, s) for s in scales))
    edge[weight <= 0] = 0
    # Retain some tonal relief even at a strong edge. Never invert a correction.
    fields['baseline_peak'] = peak
    fields['structure'] = edge
    fields['peak'] = peak*(1-.8*edge)
    meta['structure'] = dict(sigmas=list(scales), max_attenuation=.8,
                             edge_pixels=int((edge >= .5).sum()),
                             reduced_pixels=int((np.abs(peak-fields['peak']) >= .5).sum()))
