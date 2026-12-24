"""Verify GPU execution and array contracts without saving biometric data."""
import json
import sys
from pathlib import Path

import changzhao as cz
import numpy as np

a = cz.load(sys.argv[1], small=True)
gpu = sys.argv[2]
xy, scores, pose = cz.landmarks(a, gpu=gpu)
ids, names, segmentation = cz.segment(a, gpu=gpu)
skin = cz.mask(ids == names.index("face_skin"), like=a)
if (xy.shape != (133, 2) or not np.isfinite(xy).all() or scores.shape != (133,)
        or ids.shape != (256, 256) or skin.shape != a.shape[:2]):
    raise ValueError("unexpected perception output")
report = {"landmarks": len(xy), "labels": list(names), "pose": pose, "segmentation": segmentation}
with Path("perception.json").open("x", encoding="utf8") as f:
    json.dump(report, f, indent=2)
print(pose["provider"], segmentation["provider"], xy.shape, ids.shape)
