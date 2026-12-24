"""Ordered, masked CV edits on 8-bit sRGB photos."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from retouch import load, SRGB


def require(ok, message):
    if not ok:
        raise ValueError(message)


def scalar(value, low, high):
    require(type(value) in (int, float) and low <= value <= high,
            f"Expected number in [{low}, {high}], got {value!r}")
    return value


def blend(a, b, mode):
    if mode == "normal":
        return b
    if mode == "multiply":
        return a*b
    if mode == "screen":
        return a+b-a*b
    if mode == "overlay":
        return np.where(a <= .5, 2*a*b, 1-2*(1-a)*(1-b))
    if mode == "soft_light":
        d = np.where(a <= .25, ((16*a-12)*a+4)*a, np.sqrt(a))
        return np.where(b <= .5, a-(1-2*b)*a*(1-a), a+(2*b-1)*(d-a))
    if mode == "lighten":
        return np.maximum(a, b)
    if mode == "darken":
        return np.minimum(a, b)
    if mode == "difference":
        return np.abs(a-b)
    raise ValueError(f"Unknown blend mode: {mode}")


def effect(a, op, p, mask):
    def param(key, default, lo, hi):
        return scalar(p.pop(key, default), lo, hi)

    if op in ("levels", "curves"):
        channel = p.pop("channel", "rgb")
        require(channel in ("rgb", "r", "g", "b"), "Invalid channel")
        idx = slice(None) if channel == "rgb" else "rgb".index(channel)
        x = a[..., idx]
        out = a.copy()
        if op == "levels":
            low = param("black", 0, 0, 254)
            high = param("white", 255, low+1, 255)
            y = np.clip((255*x-low)/(high-low), 0, 1)**(1/param("gamma", 1, .1, 10))
        else:
            points = p.pop("points", None)
            require(isinstance(points, list) and len(points) >= 2, "Missing curve points")
            for pair in points:
                require(isinstance(pair, list) and len(pair) == 2, "Expected [input, output]")
                for v in pair:
                    scalar(v, 0, 255)
            xp, yp = np.array(points).T
            require(np.all(np.diff(xp) > 0), "Curve inputs must increase")
            y = np.interp(x*255, xp, yp)/255
        out[..., idx] = y
        return out
    if op in ("dodge", "burn"):
        ev = param("ev", .25, 0, 4)
        return a * 2**(ev if op == "dodge" else -ev)
    if op in ("blur", "high_pass", "unsharp"):
        blurred = cv2.GaussianBlur(a, (0, 0), param("radius", 2, .1, 100))
        if op == "blur":
            return blurred
        detail = a-blurred
        if op == "high_pass":
            return .5+detail
        detail[np.abs(detail) < param("threshold", 0, 0, 255)/255] = 0
        return a+param("amount", 1, 0, 5)*detail
    if op in ("heal", "clone"):
        require(mask is not None, "Repair requires an explicit mask")
        ys, xs = np.nonzero(mask)
        require(len(xs) > 0, "Empty repair region")
        if op == "heal":
            require(len(xs) < mask.size, "Missing repair context")
            return cv2.inpaint(np.rint(a*255).astype(np.uint8), (mask > 0).astype(np.uint8),
                               param("radius", 3, 1, 30), cv2.INPAINT_TELEA)/np.float32(255)
        dx, dy = p.pop("dx", None), p.pop("dy", None)
        require(type(dx) is int and type(dy) is int and
                -xs.min() <= dx < a.shape[1]-xs.max() and
                -ys.min() <= dy < a.shape[0]-ys.max(), "Invalid clone source offset")
        out = a.copy()
        out[ys, xs] = a[ys+dy, xs+dx]
        return out
    if op == "invert":
        return 1-a
    if op == "grayscale":
        return np.repeat(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)[..., None], 3, axis=2)
    raise ValueError(f"Unknown operation: {op}")


def apply(pixels, steps, base=Path(".")):
    require(pixels.dtype == np.uint8 and pixels.ndim == 3 and pixels.shape[2] in (3, 4),
            "Expected uint8 RGB or RGBA")
    require(isinstance(steps, list) and steps, "Expected a nonempty step list")
    a = pixels[..., :3].astype(np.float32)/255

    def read_mask(name):
        require(isinstance(name, str) and name, "Invalid mask path")
        with Image.open(Path(base)/name) as im:
            require(im.size == (a.shape[1], a.shape[0]) and im.mode in ("L", "1"),
                    "Expected matching grayscale mask")
            return np.asarray(im.convert("L"), dtype=np.float32)/255

    for i, step in enumerate(steps, 1):
        require(isinstance(step, dict), f"Invalid step {i}")
        p = step.copy()
        op = p.pop("op", None)
        mode = p.pop("blend", "normal")
        weight = scalar(p.pop("opacity", 1), 0, 1)
        mask = read_mask(p.pop("mask")) if "mask" in p else None
        if "protect" in p:
            allow = 1-read_mask(p.pop("protect"))
            require(mask is not None or op not in ("heal", "clone"), "Missing repair mask")
            mask = allow if mask is None else mask*allow
        if mask is not None:
            weight = weight*mask[..., None]
        b = effect(a, op, p, mask)
        require(not p, f"Unknown step {i} fields: {list(p)}")
        target = blend(a, np.clip(b, 0, 1), mode)
        a += weight*(target-a)
        np.clip(a, 0, 1, out=a)
    result = pixels.copy()
    result[..., :3] = np.rint(a*255).astype(np.uint8)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "recipe", "out"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    try:
        require(args.out.suffix.lower() == ".png", "Output must be PNG")
        with Image.open(args.input) as im:
            require(im.mode in ("RGB", "RGBA") and "transparency" not in im.info,
                    "Use RGB or RGBA photos")
        steps = json.loads(args.recipe.read_text(encoding="utf-8-sig"))
        result = apply(load(args.input, False), steps, args.recipe.parent)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("xb") as stream:
            Image.fromarray(result).save(stream, "PNG", icc_profile=SRGB.tobytes())
    except (OSError, ValueError, cv2.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
