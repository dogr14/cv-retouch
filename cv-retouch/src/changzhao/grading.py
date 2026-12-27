"""Native-size sRGB grading. No desk state or output files."""
import cv2
import numpy as np

from .arrays import _image, mask
from ._cube import load_cube


def looks():
    """Return editable, JSON-ready starter recipes for grade(a, **looks()[name])."""
    return {
        "natural": dict(ev=.08, shadows=12, highlights=-6, contrast=1,
                        saturation=-2, steps=[
                            dict(op="curves", points=[[0, 0], [48, 49], [145, 150],
                                                      [215, 216], [255, 255]])]),
        "celadon": dict(ev=.04, shadows=5, highlights=-8, saturation=-7, steps=[
            dict(op="curves", points=[[0, 4], [45, 40], [155, 159], [255, 251]]),
            dict(op="color_balance", shadows=[-7, 4, 11], midtones=[-5, 2, 5],
                 highlights=[-2, 1, 3]),
            dict(op="hsl", center=156, width=25, falloff=32, hue=9, saturation=5,
                 luma=dict(low=28, high=214, feather=26))]),
        "amber": dict(ev=.06, warmth=10, shadows=10, highlights=-9, steps=[
            dict(op="curves", points=[[0, 6], [60, 59], [142, 150], [255, 249]]),
            dict(op="split_tone", shadow_hue=243, shadow_strength=3,
                 highlight_hue=37, highlight_strength=8, balance=2),
            dict(op="selective_color", group="reds", mode="relative", cyan=4)]),
    }


def _rolloff(source, target):
    """After half the available headroom, approach the endpoint with a smooth knee."""
    delta = target - source
    room = np.where(delta > 0, 1 - source, source)
    distance = np.abs(delta)
    # f(x) = 1 - 1/(4*x) joins f(x) = x at x = 0.5 with the same slope.
    compressed = room - .25 * room * room / np.maximum(distance, 1e-12)
    return np.where(distance > .5 * room, source + np.copysign(compressed, delta), target)


def _weights(a, name, values):
    if values is None:
        return None
    values = np.asarray(values)
    if values.shape != a.shape[:2]:
        raise ValueError(f"{name} must match the original image. Resize explicitly with cz.mask(like=image).")
    return values


def _render_pixels(rgb, config, operations, cube, lut_strength, headroom=True, opacity=None):
    """Render one selected block. Fitting and final grading share rounding and gamut rules."""
    import color_ops
    import retouch_core as core
    import working_color as work

    peak = core.maximum(rgb)
    base = any(config.values())
    use_lut = cube is not None and lut_strength > 0
    encoded = None
    if base:
        linear = work.linear(rgb.astype(np.float32) / peak, "sRGB")
        target = core.grade_linear(linear, config)
        if headroom:
            target = _rolloff(linear, target)
        encoded = work.encode(np.clip(target, 0, 1), "sRGB")
    target = color_ops.transform(rgb, operations, encoded=encoded)
    if use_lut:
        filtered = cube.sample(target / peak) * peak
        if lut_strength == 1:
            target = filtered
        else:
            target += (filtered - target) * lut_strength
    # For a full base adjustment subtracting and re-adding the source can
    # move a 16-bit half-step across the rounding boundary.
    if opacity is None:
        mixed = target
    else:
        mixed = rgb + (target - rgb) * opacity
        if base or use_lut:
            np.copyto(mixed, target, where=opacity == 1)
    np.rint(mixed, out=mixed)
    if headroom:
        mixed[(rgb != 0) & (mixed <= 0)] = 1
        mixed[(rgb != peak) & (mixed >= peak)] = peak - 1
    return mixed.clip(0, peak).astype(rgb.dtype)


def grade(a, weights=None, *, protect=None, strength=1, ev=0, warmth=0, tint=0,
          contrast=0, shadows=0, highlights=0, saturation=0, steps=None,
          lut=None, lut_strength=1, lut_sha256=None, headroom=True, report=False):
    """Grade a copy of sRGB uint8/uint16 RGB(A) with exact native masks.
    ev is linear exposure in stops (-3..3). Other base controls are -100..100.
    weights and protect are H x W float 0..1, bool or uint8 0..255. Final blend
    is strength * weights * (1 - protect). Only fully opaque pixels can change.
    steps is an ordered list of up to 12 color/2 operations. Use cz.describe('grade')
    for their schema. After steps, lut selects a built-in name or a local sRGB
    3D .cube file at lut_strength (0..1). Supply lut_sha256 to pin the file.
    See cz.filters() for recipes. headroom softens base clipping and reserves one
    code value at new endpoints. report=True returns (array, stats) with pixel
    counts and the resolved LUT recipe in stats["filter"] when applicable.
    """
    import color_ops
    import retouch_core as core

    h, w = _image(a).shape[:2]
    peak = core.maximum(a)
    core.number(strength, 0, 1, "strength")
    core.number(lut_strength, 0, 1, "lut_strength")
    if lut is None and (lut_strength != 1 or lut_sha256 is not None):
        raise ValueError("lut_strength and lut_sha256 require lut")
    if type(headroom) is not bool or type(report) is not bool:
        raise ValueError("headroom and report must be boolean")
    config = dict(ev=ev, warmth=warmth, tint=tint, contrast=contrast,
                  shadows=shadows, highlights=highlights, saturation=saturation)
    for name, value in config.items():
        limit = 3 if name == "ev" else 100
        core.number(value, -limit, limit, name)
    operations = [] if steps is None else color_ops.validate(
        dict(color=color_ops.VERSION, steps=steps))
    weights = _weights(a, "weights", weights)
    protect = _weights(a, "protect", protect)
    stats = dict(selected=0, changed=0, new_black=0, new_white=0,
                 new_clipped=0, max_delta=0)
    cube = None
    if lut is not None:
        cube, stats["filter"] = load_cube(lut, lut_sha256, lut_strength)
        stats["lut_size"] = cube.size
    out = a.copy()
    rows = max(1, min(256, 262144 // w))
    for top in range(0, h, rows):
        section = slice(top, top+rows)
        src = a[section]
        alpha = np.full(src.shape[:2], strength, np.float32)
        if weights is not None:
            alpha *= mask(weights[section])
        if protect is not None:
            alpha *= 1 - mask(protect[section])
        if src.shape[2] == 4:
            alpha[src[:, :, 3] != peak] = 0
        pick = alpha > 0
        if not pick.any():
            continue
        rgb = src[:, :, :3][pick]
        result = _render_pixels(rgb, config, operations, cube, lut_strength, headroom,
                                alpha[pick, None])
        out[section, :, :3][pick] = result
        if report:
            black = np.any((result == 0) & (rgb != 0), axis=1)
            white = np.any((result == peak) & (rgb != peak), axis=1)
            stats["selected"] += len(rgb)
            stats["changed"] += int(np.count_nonzero(np.any(result != rgb, axis=1)))
            stats["new_black"] += int(black.sum())
            stats["new_white"] += int(white.sum())
            stats["new_clipped"] += int((black | white).sum())
            stats["max_delta"] = max(stats["max_delta"], int(cv2.absdiff(rgb, result).max()))
    return (out, stats) if report else out
