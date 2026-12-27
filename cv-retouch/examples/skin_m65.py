"""M6.5 masked frequency separation. All delta values are in 8-bit sRGB units."""
import cv2 as cv
import numpy as np


def masked_average(values, weight, sigma):
    """Normalize each convolution by valid skin support to avoid sampling across a lock."""
    def blur(x):
        return cv.GaussianBlur(x,(0,0),sigma,borderType=cv.BORDER_REFLECT_101)
    denominator = blur(weight)
    return np.where(denominator > .03, blur(values*weight)/np.maximum(.03,denominator), values)


def frequency_delta(rgb, weight, d, meta):
    """Preserve pores; reduce variation at a scale between fine texture and face shape."""
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    fine = float(np.clip(d*.006, .72, 3.2))
    medium = float(np.clip(d*.033, 1.65, 17.))
    surface = masked_average(y, weight, fine)
    local = masked_average(surface, weight, medium)
    residual = y-surface
    band = surface-local
    core = weight > .35
    fine_mad = float(np.median(np.abs(residual[core])))
    band_mad = float(np.median(np.abs(band[core])))
    # Smooth the mid band more on uneven faces. Dampen only a small fraction
    # of fine detail where the measured residual is already conspicuous.
    low = float(np.clip(.20+.10*band_mad, .22, .56))
    high = float(np.clip((fine_mad-.6)*.032, 0, .065))
    gain = 1/(1+(np.abs(band)/10.)**2)
    delta = -(low*band + high*residual)*gain
    meta['frequency'] = dict(sigma_fine=fine, sigma_mid=medium, fine_mad=fine_mad,
                             mid_mad=band_mad, low=low, high=high)
    return np.where(weight>0,delta,0).astype('f')


def skin_plan(rgb, weight, d, points):
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8
            or weight.shape != rgb.shape[:2] or weight.dtype != np.float32
            or not np.isfinite(weight).all() or weight.min()<0 or weight.max()>1
            or not np.isfinite(d) or d < 25 or not (weight>.35).any()
            or points.shape!=(68,2) or not np.isfinite(points).all()):
        raise ValueError('Invalid face crop, landmarks, or weight')
    meta = {}
    spots, confidence = spot_correction(rgb, weight, d, meta)
    dodge, under_eye, folds = dodge_burn(rgb, weight, d, points, meta)
    texture = frequency_delta(rgb, weight, d, meta)
    # Bring gently shadowed midtones toward the same face's lit skin, without
    # normalizing different complexions to a fixed target or flattening deep shadows.
    y = cv.cvtColor(rgb.astype('f'), cv.COLOR_RGB2GRAY)
    lit = float(np.percentile(y[weight > .35], 70))
    distance = lit-masked_average(y, weight, float(np.clip(.035*d, 1.5, 16)))
    shoulder = np.clip((distance-2)*.16, 0, 2.8)*np.clip((55-distance)/24, 0, 1)
    shoulder[weight<=0] = 0
    meta['shadow'] = dict(reference=lit, pixels=int((shoulder>.5).sum()))
    fields = dict(shoulder=shoulder, spots=spots, confidence=confidence, dodge=dodge, under_eye=under_eye,
                  folds=folds, frequency=texture)
    for name, field in fields.items():
        if field.shape != weight.shape or not np.isfinite(field).all() or field[weight<=0].any():
            raise ValueError('Invalid correction field '+name)
    # Combine corrections once. The mask softens all adjustments inside its boundary.
    # Limit the combined per-pixel excursion without changing the channel differences.
    mixed = texture + dodge + spots + shoulder
    limit = np.clip(np.minimum(rgb.min(2).astype('f')-1,254-rgb.max(2).astype('f')),0,14)
    peak = 14*np.tanh(mixed*1.65/14) * weight
    fields['peak'] = np.clip(peak,-limit,limit)
    return fields,meta


STRENGTHS = {'light':.42, 'balanced':.73, 'strong':1.0}


def render_skin(roi, peak, strength):
    if not 0 < strength <= 1 or peak.shape!=roi.shape[:2] or not np.isfinite(peak).all():
        raise ValueError('Invalid correction or strength')
    shift = np.rint(peak*strength).astype(np.int16)
    if np.any(np.abs(peak)>14) or (roi.shape[2]==4 and shift[roi[...,3]!=255].any()):
        raise ValueError('Nonopaque or excessive correction')
    adjusted = roi[...,:3].astype(np.int16) + shift[...,None]
    changed = shift != 0
    if (adjusted[changed] <= 0).any() or (adjusted[changed] >= 255).any():
        raise ValueError('Output would clip')
    result = roi.copy()
    result[...,:3] = adjusted
    return result
