import importlib.util
from pathlib import Path
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location(
    "stability", Path(__file__).resolve().parents[1] / "examples/stability_m64.py")
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


class StabilityTests(unittest.TestCase):
    def test_geometry(self):
        points = np.ones((68, 2))
        def valid(span=30, score=.8, yaw=.5):
            return trial.reliable(points, span, score, yaw, (100, 100))
        self.assertTrue(valid())
        for args in (dict(span=24), dict(score=np.nan), dict(score=.49),
                     dict(yaw=.16), dict(yaw=.84)):
            self.assertFalse(valid(**args))
        points[0, 1] = 100
        self.assertFalse(valid())
        points[0, 1] = np.nan
        self.assertFalse(valid())

    def test_output_limits(self):
        before = np.full((2, 2, 4), 128, np.uint8)
        allowed = np.eye(2, dtype=bool)
        for channel, value, reason in [
            (0, 142, None), (0, 143, "skip_delta"), (0, 255, "skip_clip"),
            (1, 0, "skip_clip"), (3, 129, "skip_alpha"), (2, 128, "skip_no_change")
        ]:
            after = before.copy()
            after[0, 0, channel] = value
            self.assertEqual(trial.check_output(before, after, allowed), reason)
        after[0, 1, 0] += 1
        self.assertEqual(trial.check_output(before, after, allowed), "skip_boundary")
