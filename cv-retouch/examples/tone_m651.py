"""M6.5.1 adaptive relief for gently shaded skin in weak correction plans."""
import cv2 as cv
import numpy as np


def limit_quantization(rgb, weight, d, previous, proposed):
    """Test the rounded three-level output on smooth faces for added fine edges."""
    core = weight>.35
    y = cv.cvtColor(rgb.astype('f'),cv.COLOR_RGB2GRAY)
    sigma = float(np.clip(.004*d,.65,2.5))
    mass = np.maximum(cv.GaussianBlur(weight,(0,0),sigma),1e-6)

    def energy(values):
        mean = cv.GaussianBlur(values*weight,(0,0),sigma)/mass
        return float(np.sqrt(np.mean((values[core]-mean[core])**2)))

    # A common scale keeps the order of the three levels intact. Do not
    # amplify tiny rounding differences when the starting signal is near zero.
    ceiling = max(.05,energy(y)*1.04)
    for scale in (1.,.5,.25):
        trial = proposed if scale==1 else previous+(proposed-previous)*scale
        for strength in (.42,.73,1.):
            value = energy(y+np.rint(trial*strength))
            if value>ceiling and value>energy(y+np.rint(previous*strength))*1.01:
                break
        else:
            return trial,scale
    return previous,0.


def adapt_tone(rgb, weight, d, points, fields, meta):
    """Add a low-frequency lift before the common three-strength renderer."""
    peak = fields['peak']
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8
            or weight.shape != rgb.shape[:2] or weight.dtype != np.float32
            or not np.isfinite(weight).all() or weight.min() < 0 or weight.max() > 1
            or peak.shape != weight.shape or not np.isfinite(peak).all()
            or np.max(np.abs(peak)) > 14 or peak[weight == 0].any()
            or not np.isfinite(d) or d < 25 or not (weight > .35).any()
            or points.shape != (68, 2) or not np.isfinite(points).all()):
        raise ValueError('Invalid skin plan for tonal adjustment')

    # Measure the continuous balanced result so rounding does not control gain.
    core = weight > .35
    baseline = float(np.mean(np.abs(peak[core]))) * .73
    gain = float(np.clip((1.85 - baseline)/1.25, 0, 1))
    # At less than a third of a code level of fine detail even rounding may
    # show up as artificial texture. Retain half the gain on very smooth skin.
    fine = float(meta.get('frequency', {}).get('fine_mad', 1.))
    gain *= float(np.clip(fine*3, .5, 1))
    radius = max(2, round(.046*d))
    stats = meta['tone'] = dict(radius_px=radius, balanced_before=round(baseline, 5),
                                gain=round(gain, 5), pixels=0, max_lift=0., detail_scale=1.)
    if gain == 0:
        return

    def smooth(a):
        # Three box passes approximate a Gaussian at constant cost per pixel.
        k = 2*radius+1
        for _ in range(3):
            a = cv.blur(a, (k, k), borderType=cv.BORDER_CONSTANT)
        return a

    # Divide by the blurred support so locked hair, glints and makeup contribute
    # neither to the tone estimate nor to the local contrast gate.
    y = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY).astype('f')
    mass = smooth(weight)
    denominator = np.maximum(mass, 1e-6)
    surface = smooth(y*weight)/denominator
    variance = smooth(y*y*weight)/denominator - surface*surface
    spread = np.sqrt(np.maximum(variance, 0))
    reference = float(np.percentile(surface[core], 78))
    depth = reference - surface
    lift = np.clip((depth - 1.25)*.39, 0, 4.75)
    lift *= np.clip((50 - depth)/22, 0, 1)
    lift *= np.clip((19 - spread)/11, 0, 1)
    lift *= np.clip((mass - .06)/.22, 0, 1)
    # Limit isolated spikes of the feather where the surrounding mass is low.
    lift *= gain * np.minimum(weight, 1.2*mass)

    # The incoming plan is already feathered. Apply the feather only to the
    # increment and preserve both its absolute bound and channel headroom.
    limit = np.minimum(14*weight, 254-rgb.max(2).astype('f'))
    limit = np.minimum(limit, rgb.min(2).astype('f')-1)
    limit = np.maximum(limit, 0)
    final = np.clip(peak + lift, -limit, limit).astype('f', copy=False)
    if fine<.5 and np.any(final!=peak):
        final,stats['detail_scale'] = limit_quantization(rgb,weight,d,peak,final)
    fields['peak'] = final
    actual = final - peak
    stats.update(reference=round(reference, 4), pixels=int((actual >= .5).sum()),
                 max_lift=round(float(actual.max()), 4))
