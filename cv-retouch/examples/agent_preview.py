"""Create a light sRGB proof from the input without touching the original."""
import sys
import changzhao as cz
import numpy as np

photo = cz.load(sys.argv[1], small=True)
# Taper the lift at either end of the tonal range.
rgb = photo[:, :, :3].astype(np.float32) / 255
luma = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
weights = 4 * luma * (1 - luma)
if photo.shape[2] == 4:
    weights[photo[:, :, 3] != 255] = 0
proof = cz.apply(photo, weights, exposure=int(sys.argv[2]) if len(sys.argv) > 2 else 10)
cz.save(proof, "proof.png")
cz.save(cz.compare(photo, proof), "compare.png")
print("Changed pixels:", np.count_nonzero(np.any(photo != proof, axis=2)))
