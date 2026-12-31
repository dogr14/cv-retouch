"""Model-free inference for loopback and Edge import checks."""
import numpy as np

import changzhao  # noqa: F401 - Initialize legacy script imports.
import style_m13
import portrait_masks
from pearl_core import BODY, FACE


def synthetic_inference(image, gpu, *, fine=True):
    """Match the geometry in test_pearl_m13 without requiring model weights."""
    ids = np.full((1024, 1024), BODY, np.uint8)
    ids[:520] = FACE
    ids[:, 900:] = 4
    points = np.tile([.5, .4], (68, 1))
    points[[0, 16, 36, 39, 42, 45]] = [[.2, .4], [.8, .4], [.3, .35], [.42, .35], [.58, .35], [.7, .35]]
    maps = style_m13.local_maps(ids, np.full_like(ids, 255), points, "detail")
    return maps, points.tolist(), "detail", {"segmentation": portrait_masks.VERSION}
