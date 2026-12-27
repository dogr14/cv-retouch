import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np

spec = importlib.util.spec_from_file_location(
    "pose", Path(__file__).resolve().parents[1] / "examples/pose_m641.py")
pose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pose)


def fake(x, y, score=.8):
    xy = np.tile([float(x), float(y)], (133, 1))
    xy[59:65, 0] -= 20
    xy[65:71, 0] += 20
    return xy, np.full(133, score), dict(provider="test")


class PoseTests(unittest.TestCase):
    def setUp(self):
        self.img = np.zeros((900, 600, 3), np.uint8)
        self.probs = np.zeros((90, 60, 1), np.float32)
        self.probs[25:35, 25:35] = .9
        self.meta = {}

    def run_pose(self, *predictions):
        with patch.object(pose.cz, "landmarks", side_effect=predictions):
            return pose.locate(self.img, self.probs, ["face_skin"], self.meta)

    def test_preserve(self):
        got = self.run_pose(fake(300, 300))
        self.assertEqual(self.meta["pose_method"], "full")
        np.testing.assert_array_equal(got[1], [280, 300])

    def test_offsets(self):
        f, a, b, d = self.run_pose(fake(50, 50, .1), fake(155, 140))
        self.assertEqual(self.meta["pose_method"], "crop")
        np.testing.assert_array_equal(f[30], [300, 300])
        np.testing.assert_array_equal(a, [280, 300])
        np.testing.assert_array_equal(b, [320, 300])
        self.assertEqual(d, 40)

    def test_ambiguous(self):
        self.probs[60:70, 10:20] = .9
        self.assertIsNone(self.run_pose(fake(50, 50, .1)))
        self.assertEqual(self.meta["pose_reason"], "ambiguous_islands")

    def test_reject_mismatch(self):
        self.assertIsNone(self.run_pose(fake(50, 50, .1), fake(75, 75)))
        self.assertEqual(self.meta["pose_reason"], "retry_mismatch")

    def test_profile(self):
        xy, scores, info = fake(300, 300)
        xy[53, 0] += 18
        self.assertIsNone(self.run_pose((xy, scores, info)))
        self.assertEqual(self.meta["pose_reason"], "confident_profile")
