"""Scale-aware, masked light balancing on upright native skin crops."""
import cv2 as cv
import numpy as np


def _m65_dodge_zones(p, d, y, x):
    """Estimate under-eye bands and skin lateral to the nasolabial folds."""
    eyes = np.stack((p[36:42].mean(0), p[42:48].mean(0)))
    across = eyes[1] - eyes[0]
    spacing = float(np.linalg.norm(across))
    under = np.zeros(x.shape, np.float32)
    folds = np.zeros_like(under)
    if not .8*d <= spacing <= 1.2*d:
        return under, folds
    across /= spacing
    down = np.array([-across[1], across[0]], np.float32)
    if np.dot(p[8]-eyes.mean(0), down) <= .5*d:
        return under, folds
    for eye, sign, wing, corner in ((eyes[0], -1, p[31], p[48]),
                                     (eyes[1], 1, p[35], p[54])):
        # The centre of the band sits below the protected lower eyelid.
        u = (x-eye[0])/d
        v = (y-eye[1])/d
        side = (u*across[0]+v*across[1])*sign
        low = u*down[0]+v*down[1]
        radius = ((side+.03)/.34)**2 + ((low-.255+.09*side)/.17)**2
        np.maximum(under, np.maximum(1-radius, 0)**2, out=under)
        # Shift the guide towards the cheek so it follows the shadow's
        # shoulder and preserves the crease and the lip corner.
        start = wing + sign*.11*d*across
        end = corner + sign*.145*d*across + .08*d*down
        axis = end - start
        length = float(np.linalg.norm(axis))
        if not .17*d < length < .95*d or np.dot(axis, down) < .12*d:
            continue
        axis /= length
        u, v = x-start[0], y-start[1]
        progress = (u*axis[0]+v*axis[1])/length
        lateral = (v*axis[0]-u*axis[1])/(.13*d)
        taper = np.clip(4*progress*(1-progress), 0, 1)
        np.maximum(folds, taper*np.maximum(1-lateral**2, 0)**2, out=folds)
    return under, folds


def dodge_burn(rgb, weight, d, p, meta):
    """Return unfeathered luminance offsets and two diagnostic guide maps."""
    p = np.asarray(p, np.float32)
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8
            or weight.shape != rgb.shape[:2] or not np.isfinite(weight).all()
            or weight.min() < 0 or weight.max() > 1 or p.shape != (68, 2)
            or not np.isfinite(p).all() or not np.isfinite(d) or d <= 0):
        raise ValueError('Expected upright RGB, skin weights, eye spacing and 68 points')
    d = float(d)
    active = weight > 0
    outputs = tuple(np.zeros(weight.shape, np.float32) for _ in range(3))
    stats = meta['dodge'] = dict(support=int(active.sum()), under_eye_px=0,
                                 fold_px=0, lift_px=0, burn_px=0, peak=0.)
    if not stats['support']:
        return outputs
    x0, y0, w, h = cv.boundingRect(active.astype(np.uint8))
    box = np.s_[y0:y0+h, x0:x0+w]
    skin = np.ascontiguousarray(weight[box], np.float32)
    yy, xx = np.nonzero(active[box])
    under, folds = _m65_dodge_zones(p, d, (yy+y0).astype('f'), (xx+x0).astype('f'))
    lum = cv.cvtColor(rgb[box], cv.COLOR_RGB2GRAY).astype('f')

    def smooth(a, radius):
        # Three boxes approximate a Gaussian in linear time at large scales.
        k = 2*max(1, round(radius))+1
        for _ in range(3):
            a = cv.blur(a, (k, k), borderType=cv.BORDER_CONSTANT)
        return a

    def local(a, s):
        return smooth(a, s)[yy, xx]

    fine, broad = .021*d, .112*d
    mass = local(skin, broad)
    weighted = lum*skin
    center = local(weighted, fine)/np.maximum(local(skin, fine), 1e-6)
    average = local(weighted, broad)/np.maximum(mass, 1e-6)
    variance = local(weighted*lum, broad)/np.maximum(mass, 1e-6)-average**2
    # Suppress low-support islands, steep edges and deep directional shadows.
    confidence = np.clip((mass-.055)/.21, 0, 1)
    confidence *= np.clip((32-np.sqrt(np.maximum(variance, 0)))/18, 0, 1)
    residual = average-center
    strength = np.maximum(np.abs(residual)-.8, 0)*confidence
    strength *= np.clip((34-np.abs(residual))/14, 0, 1)
    guide = np.maximum(under, .75*folds)
    dodge = np.minimum(strength*(.32+.28*guide), 8)
    burn = np.minimum(strength*.23, 5)
    delta = np.where(residual > 0, dodge, -burn)
    for target, values in zip(outputs, (delta, under, folds)):
        target[box][yy, xx] = values
    stats.update(under_eye_px=int((under>.1).sum()), fold_px=int((folds>.1).sum()),
                 lift_px=int((delta>=.5).sum()), burn_px=int((delta<=-.5).sum()),
                 peak=round(float(np.max(np.abs(delta))), 4))
    return outputs
