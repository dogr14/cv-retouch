"""Scale-aware appearance cues for fine features missed by semantic parsing."""
import cv2 as cv
import numpy as np


def detail_guards(roi, d, base, meta):
    """Return hard locks on plausible skin. These cues do not classify objects."""
    if (roi.ndim != 3 or roi.shape[2] not in (3, 4) or roi.dtype != np.uint8
            or base.shape != roi.shape[:2] or base.dtype != bool
            or not np.isfinite(d) or d <= 0):
        raise ValueError("Expected uint8 RGB(A), boolean skin and positive eye spacing")
    valid = base.copy()
    if roi.shape[2] == 4:
        valid &= roi[..., 3] == 255
    count = int(valid.sum())
    evidence = meta["detail_cues"] = dict(method="appearance", skin_pixels=count)
    if not count:
        return {k: valid.copy() for k in ("strands", "pigment", "glints", "lines")}

    ycc = cv.cvtColor(roi[..., :3], cv.COLOR_RGB2YCrCb)
    local = cv.GaussianBlur(ycc, (0, 0), max(1.2, .018*d))
    delta = cv.absdiff(ycc, local)
    luminance = ycc[..., 0]

    # Connected light and dark ridges catch pale fibers as well as eyeliner.
    # Discard short isolated texture responses before adding a small margin.
    ridges = (delta[..., 0] >= 13).astype(np.uint8)
    _, labels, stats, _ = cv.connectedComponentsWithStats(ridges)
    length = np.maximum(stats[:, cv.CC_STAT_WIDTH], stats[:, cv.CC_STAT_HEIGHT])
    keep = length >= max(4, round(.045*d))
    keep[0] = False
    strands = keep[labels]

    # Local edges plus a robust reference for the flat interior of paint.
    # Chroma differences are measured relative to this face under this light.
    sample = ycc[valid].astype(np.float32)
    center = np.median(sample, axis=0)
    spread = np.median(np.abs(sample[:, 1:] - center[1:]), axis=0)
    tolerance = np.clip(5*spread, 18, 36)
    chroma_outlier = np.any(np.abs(ycc[..., 1:] - center[1:]) > tolerance, axis=2)
    pigment = (chroma_outlier | (delta[..., 1:].max(axis=2) >= 11)
               | (luminance < center[0] - 64) | (delta[..., 0] >= 34))
    glints = ((luminance >= 248) |
              ((luminance >= 209) & (luminance.astype(np.int16) - local[..., 0] >= 18)))

    # Narrow lines can continue well below eye make-up after losing contrast.
    # Follow a coherent dark ridge at both strong and weak thresholds.
    width = max(2, round(.035*d))
    brush = cv.getStructuringElement(cv.MORPH_ELLIPSE, (width*2+1,)*2)
    smooth = cv.GaussianBlur(luminance, (0,0), max(.65, .005*d))
    response = cv.morphologyEx(smooth, cv.MORPH_BLACKHAT, brush)
    n, cc, boxes, _ = cv.connectedComponentsWithStats((response >= 6).astype('uint8'))
    peak = np.zeros(n, np.uint8)
    np.maximum.at(peak, cc, response)
    coherent = (boxes[:,2:4].max(1) >= max(6, .08*d)) & (peak >= 13)
    coherent[0] = False
    lines = coherent[cc]
    radius = max(1, round(.009*d))
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (radius*2+1,)*2)
    masks = {name: valid & (cv.dilate(seed.astype(np.uint8), kernel) != 0)
             for name, seed in (("strands", strands), ("pigment", pigment), ("glints", glints), ("lines", lines))}
    evidence.update(margin_px=radius, median_ycrcb=center.tolist(),
                    tolerance_crcb=tolerance.tolist(),
                    locked={key: int(mask.sum()) for key, mask in masks.items()},
                    union=int(np.logical_or.reduce(list(masks.values())).sum()))
    return masks
