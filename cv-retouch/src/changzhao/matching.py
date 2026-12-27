"""Bounded reference-color search returning ordinary, portable grade recipes."""
import numpy as np

from ._cube import filters, load_cube
from .arrays import _image, mask
from .grading import _render_pixels, _weights


_LIMIT = 8192
# Relative scales in Lab units. Give scene-wide hue less influence than neutrals.
_SCALES = dict(L10=5, L25=6, L50=5, L75=6, L90=5, L98=7,
               C50=6, C90=8, C98=12, a50=10, b50=10,
               dark_a=4, dark_b=4, bright_a=4, bright_b=4)


def _sample(image, selection, protect, name):
    """Stratify by cumulative mask mass so small disconnected selections survive."""
    h, w, channels = _image(image).shape
    selection = _weights(image, name + " weights", selection)
    protect = _weights(image, "protect", protect)
    peak = np.iinfo(image.dtype).max
    rows = max(1, 262144 // w)

    def mass(start):
        section = slice(start, start+rows)
        values = image[section]
        weights = np.ones(values.shape[:2], np.float32)
        if selection is not None:
            weights *= mask(selection[section])
        if protect is not None:
            weights *= 1 - mask(protect[section])
        if channels == 4:
            weights[values[:, :, 3] != peak] = 0
        return weights

    if channels == 3 and selection is None and protect is None:
        n = min(h*w, _LIMIT)
        idx = (_strata(n) * (h*w)).astype(np.int64)
        return image[idx // w, idx % w], n

    chunks = []
    count = 0
    for start in range(0, h, rows):
        values = mass(start)
        count += int(np.count_nonzero(values))
        chunks.append(values.sum(dtype=np.float64))
    if not count:
        raise ValueError(f"{name} has no fully opaque pixels with positive weight")
    ends = np.cumsum(chunks)
    targets = _strata(min(count, _LIMIT)) * ends[-1]
    indices = []
    left, base = 0, 0.
    for start, end in zip(range(0, h, rows), ends):
        right = np.searchsorted(targets, end)
        if right > left:
            cdf = np.cumsum(mass(start), dtype=np.float64)
            pos = np.searchsorted(cdf, targets[left:right] - base, side="right")
            indices.append(start*w + pos)
        left, base = right, end
    idx = np.concatenate(indices)
    return image[idx // w, idx % w, :3], int(np.unique(idx).size)


def _strata(n):
    # Fixed jitter prevents systematic alignment with rows or repeated textures.
    return (np.arange(n) + np.random.default_rng(0).random(n)) / n


def _adjustments(p):
    # The 64-code spacing and +/-18 limit keep the tone curve strictly increasing.
    result = {}
    steps = []
    if any(p[:3]):
        steps.append(dict(op="curves", points=[[0, 0], [64, 64+p[0]], [128, 128+p[1]],
                                               [192, 192+p[2]], [255, 255]]))
    if p[3]:
        result["saturation"] = p[3]
    if any(p[4:]):
        steps.append(dict(op="color_balance", shadows=[p[4], 0, p[5]],
                          midtones=[p[6], 0, p[7]], highlights=[p[8], 0, p[9]]))
    if steps:
        result["steps"] = steps
    return result


def match(source, reference, weights=None, *, reference_weights=None, protect=None,
          use_filters=True, report=False):
    """Fit a JSON grade recipe to the color distribution of another sRGB photo.
    Accepts different sizes and uint8/uint16 RGB(A). Only fully opaque pixels
    contribute. Analysis samples weights * (1 - protect) on source and
    reference_weights on reference. Pass source masks again to cz.grade when
    rendering. The returned recipe contains no image, mask or reference path.
    use_filters=False searches only editable curve, saturation and color balance.
    report=True returns (recipe, diagnostics). Distances measure sampled Lab
    statistics at full recipe strength before local blending, not aesthetic quality.
    """
    import color_ops
    from style_curves import signature

    if type(report) is not bool or type(use_filters) is not bool:
        raise ValueError("report and use_filters must be boolean")
    rgb, n = _sample(source, weights, protect, "source")
    ref, m = _sample(reference, reference_weights, None, "reference")
    base = signature(rgb, extended=True)
    goal = signature(ref, extended=True)
    keys = [key for key in _SCALES if key in base and key in goal]
    warnings = []
    weak = min(n, m) < 32
    if weak:
        warnings.append("few_samples")
    if min(base["L90"]-base["L10"], goal["L90"]-goal["L10"]) < 5:
        warnings.append("narrow_tonal_range")
    if len(keys) < len(_SCALES):
        warnings.append("limited_neutral_evidence")
    if abs(base["L50"] - goal["L50"]) > 20:
        warnings.append("large_lightness_difference")

    def distance(values):
        # A candidate cannot improve its score by destroying usable neutrals.
        return sum(abs(values[k]-goal[k])/_SCALES[k] if k in values else 4.
                   for k in keys) / len(keys)

    before = distance(base)
    best_score, best_recipe, best_stats = before, {}, base
    scores = {"adjustments": before}
    trials = 1

    def measure(p, preset, cube):
        nonlocal best_score, best_recipe, best_stats, trials
        recipe = {**_adjustments(p), **preset}
        config = dict(ev=0, warmth=0, tint=0, contrast=0, shadows=0, highlights=0,
                      saturation=p[3])
        steps = []
        if "steps" in recipe:
            steps = color_ops.validate(dict(color=color_ops.VERSION, steps=recipe["steps"]))
        amount = preset.get("lut_strength", 0)
        result = _render_pixels(rgb, config, steps, cube, amount)
        values = signature(result, extended=True)
        raw = distance(values)
        name = preset.get("lut", "adjustments")
        scores[name] = min(scores.get(name, raw), raw)
        trials += 1
        # Prefer smaller adjustments when sampled statistics are almost tied.
        penalty = .006 * sum((x / limit)**2 for x, limit in zip(p, limits))
        score = raw + penalty + .01 * amount
        if score < best_score - 1e-8:
            best_score, best_recipe, best_stats = score, recipe, values
        return score

    limits = (18, 18, 18, 24, 8, 8, 8, 8, 8, 8)
    zero = (0,) * len(limits)
    groups = [(0, 1, 2), (0,), (1,), (2,), (3,)]
    if not weak:
        if "dark_a" in keys:
            groups.extend([(4,), (5,)])
        if "dark_a" in keys or "bright_a" in keys:
            groups.extend([(6,), (7,)])
        if "bright_a" in keys:
            groups.extend([(8,), (9,)])

    def refine(start_score, preset, cube):
        # Optimize adjustments separately for each finalist. LUTs follow curves
        # in grade(), so a curve fitted to the original cannot just be stacked.
        current = zero
        local_score = start_score
        seen = {zero}
        for step in (8, 4, 2, 1):
            if cube is not None and preset["lut"] != "argent":
                amount = preset["lut_strength"]
                for sign in (-1, 1):
                    trial = round(amount + sign * step * .025, 3)
                    if .1 <= trial <= 1:
                        option = dict(preset, lut_strength=trial)
                        score = measure(current, option, cube)
                        if score < local_score - 1e-8:
                            preset, local_score = option, score
                            seen = {current}
            for group in groups:
                start = current
                for sign in (-1, 1):
                    p = list(start)
                    for k in group:
                        change = step * 2 if k == 3 else step
                        p[k] = max(-limits[k], min(limits[k], p[k]+sign*change))
                    key = tuple(p)
                    if key in seen:
                        continue
                    seen.add(key)
                    score = measure(key, preset, cube)
                    if score < local_score - 1e-8:
                        current, local_score = key, score

    if before > .01:
        finalists = []
        if use_filters and not weak:
            for name, lut in filters().items():
                if name == "argent" and (goal["C90"] > 3 or goal["C98"] > 6):
                    continue
                cube, _ = load_cube(name, lut["lut_sha256"], lut["lut_strength"])
                strengths = (1.,) if name == "argent" else (.5, lut["lut_strength"], 1.)
                options = []
                for amount in dict.fromkeys(strengths):
                    preset = dict(lut, lut_strength=amount)
                    options.append((measure(zero, preset, cube), preset, cube))
                # Keep a second starting strength. A stronger look with a lifting
                # curve can have the same apparent contrast as a weak look.
                finalists.append(sorted(options, key=lambda item: item[0])[:2])
        if distance(best_stats) > 0:
            refine(before, {}, None)
            for options in sorted(finalists, key=lambda items: items[0][0])[:2]:
                if best_score < .01:
                    break
                for entry in options:
                    refine(*entry)

    if best_recipe.get("lut") == "argent" and (weights is not None or protect is not None):
        warnings.append("partial_monochrome")
    if not report:
        return best_recipe
    return best_recipe, dict(samples=dict(source=n, reference=m), source=base, reference=goal,
                             matched=best_stats, features=keys, distance_before=before,
                             distance_after=distance(best_stats), trials=trials,
                             best_distance_by_family=scores, warnings=warnings)
