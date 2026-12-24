"""Array adapters for the existing engine, without review desk state."""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def _image(a):
    if (not isinstance(a, np.ndarray) or a.ndim != 3 or a.shape[2] not in (3, 4)
            or min(a.shape[:2]) < 1 or a.dtype not in (np.uint8, np.uint16)):
        raise ValueError("expected nonempty RGB(A) uint8 or uint16")
    return a


def load(path, *, small=False, high_precision=False):
    """Read sRGB RGB(A). small caps long side at 1280. high_precision returns uint16.
    RAW can write a shared cache, so develop it separately before a restricted run.
    """
    import source_io
    return _image(source_io.load(Path(path), small=small, high_precision=high_precision))


def save(a, path):
    """Write a new sRGB PNG at native depth. Never replace a file."""
    import working_color
    _image(a)
    path = Path(path)
    if path.suffix.lower() != ".png":
        raise ValueError("only .png is supported")
    profile = working_color.profile("sRGB")
    if a.dtype == np.uint16:
        import precision_io
        precision_io.png(path, np.ascontiguousarray(a), profile)
    else:
        with path.open("xb") as f:
            Image.fromarray(a).save(f, "PNG", icc_profile=profile)
    return path


def preview(a, *, size=1280):
    """Return a new 8-bit sRGB preview with longest edge at most size pixels."""
    import source_io
    if type(size) is not int or size < 1:
        raise ValueError("positive size required")
    h, w = _image(a).shape[:2]
    factor = min(1, size / max(h, w))
    dims = max(1, round(w * factor)), max(1, round(h * factor))
    out = cv2.resize(a, dims, interpolation=cv2.INTER_AREA)
    return source_io.eight(out) if a.dtype == np.uint16 else out


def compare(before, after, *, size=960):
    """Return side-by-side uint8 previews of matching images, before on left."""
    if _image(before).shape != _image(after).shape:
        raise ValueError("image shapes differ")
    return np.hstack([preview(a, size=size) for a in (before, after)])


def mask(weights, *, like=None, feather=0):
    """Convert bool, uint8 (0..255) or float (0..1) to independent float32 weights.
    Optionally resize to the image like, then blur with sigma feather in pixels.
    """
    a = np.asarray(weights)
    if a.ndim != 2 or not a.size or (a.dtype != np.uint8 and a.dtype.kind not in "bf"):
        raise ValueError("expected 2D bool, uint8 or float weights")
    a = a.astype(np.float32)
    if np.asarray(weights).dtype == np.uint8:
        a /= 255
    if not (0 <= a.min() and a.max() <= 1 and 0 <= feather <= 256):
        raise ValueError("weights outside 0..1 or invalid feather")
    if like is not None and a.shape != _image(like).shape[:2]:
        a = cv2.resize(a, like.shape[1::-1], interpolation=cv2.INTER_LINEAR)
    if feather:
        a = cv2.GaussianBlur(a, (0, 0), feather)
    return a.clip(0, 1)


def frequency(a, weights, *, low, high, scale=1.0):
    """Return a copy with frequency separation. low/high 0..1, scale in (0, 8]."""
    import portrait
    if not (0 <= low <= 1 and 0 <= high <= 1 and 0 < scale <= 8):
        raise ValueError("invalid frequency settings")
    out = _image(a).copy()
    portrait.frequency_patch(out, mask(weights, like=a), low, high, scale)
    return out


def apply(a, weights, *, exposure=0, warmth=0, saturation=0):
    """Local adjustment on a copy via the engine's 1024 grid. Integer steps:
    exposure and saturation -50..50, warmth -30..30. No desk commit or proof.
    """
    import portrait_pipeline as pp
    step = dict(op="local", exposure=exposure, warmth=warmth, saturation=saturation)
    pp.validate(dict(pipeline=pp.VERSION, scope={"whole": True}, steps=[step]))
    grid = cv2.resize(mask(weights), (1024, 1024), interpolation=cv2.INTER_LINEAR)
    out = _image(a).copy()
    pp.apply_step(out, np.rint(grid * 255).astype(np.uint8), None, None, step)
    return out


def warp(a, moves, *, protect=None):
    """Return a warped copy. moves is a list of dicts with start/end [x,y] in 0..1
    and radius as fraction of the shorter side. Displacement <= 15% of radius.
    protect is a native-size boolean or 0/255 uint8 hard lock.
    """
    import retouch_core as core
    h, w = _image(a).shape[:2]
    core.validate_moves(moves, dict(width=w, height=h), "moves")
    locked = None
    if protect is not None:
        lock = np.asarray(protect)
        if lock.shape != (h, w) or not (lock.dtype == bool or
                (lock.dtype == np.uint8 and np.all((lock == 0) | (lock == 255)))):
            raise ValueError("expected native hard lock")
        locked = (lock != 0).astype(np.uint8) * 255
    return core.warp_image(a, None, locked, moves, None)[0] if moves else a.copy()


def landmarks(a, *, gpu):
    """GPU only. Return 133 pixel xy pairs, scores and run report. Face = xy[23:91]."""
    import parts_gpu
    b = preview(a, size=max(_image(a).shape[:2]))
    return parts_gpu.locate(b[:, :, :3], b[:, :, 3] if b.shape[2] == 4 else None, gpu)


def segment(a, *, gpu, scores=False):
    """GPU only. Return 256x256 class IDs (or HWC probabilities), class names, report.
    Use mask(ids == names.index("hair"), like=a) to select hair.
    """
    import segment_gpu
    b = preview(a, size=1280)
    data, report = segment_gpu.predict(b[:, :, :3], gpu, scores=scores)
    return data, segment_gpu.LABELS, report
