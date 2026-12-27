"""Test the self-contained script that will actually run under low integrity."""
from pathlib import Path
import unittest

import numpy as np


class TrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1] / "examples"
        code = "\n\n".join((root / name).read_text("utf8") for name in
                          ("pose_m641.py", "mask_m641.py", "orientation_m641.py", "stability_m641.py"))
        cls.worker = {"__name__": "trial"}
        exec(compile(code, "trial.py", "exec"), cls.worker)

    def test_fail_closed(self):
        check = self.worker["check_output"]
        before = np.full((3, 3, 4), 128, np.uint8)
        before[..., 3] = 255
        permitted = np.eye(3, dtype=bool)
        for value, reason in [(128, "skip_no_change"), (142, None), (143, "skip_delta"),
                              (255, "skip_clip"), (0, "skip_clip")]:
            out = before.copy()
            out[0, 0, 0] = value
            self.assertEqual(check(before, out, permitted), reason)
        out = before.copy()
        out[0, 1, 0] += 1
        self.assertEqual(check(before, out, permitted), "skip_boundary")
        before[1, 1, 3] = 150
        out = before.copy()
        out[1, 1, 0] += 1
        self.assertEqual(check(before, out, permitted), "skip_alpha")

    def test_quarter_turns(self):
        restore = self.worker["restore_points"]
        pixels = np.arange(35).reshape(5, 7)
        for turn in (-1, 1):
            frame = np.rot90(pixels, turn)
            y, x = np.indices(frame.shape)
            original = restore(np.column_stack((x.ravel(), y.ravel())), pixels.shape, turn)
            np.testing.assert_array_equal(pixels[original[:, 1], original[:, 0]], frame.ravel())

    def test_orientation_ambiguity(self):
        from unittest.mock import patch
        module = self.worker
        image = np.zeros((100, 80, 3), np.uint8)
        scores = np.ones((20, 20, 1), dtype=np.float32)
        names = ["face_skin"]
        def located(frame, evidence, classes, info):
            info["score"] = .8
            return np.full((68, 2), 35.), np.array([15., 35.]), np.array([55., 35.]), 40.
        meta = {}
        with patch.object(module["cz"], "segment", return_value=(scores, names, {})), \
                patch.dict(module, {"locate": located}):
            result, _ = module["orientation"](image, scores*0, names, None, meta)
        self.assertIsNone(result)
        self.assertEqual(meta["pose_reason"], "ambiguous_orientation")
