import importlib.util
from pathlib import Path
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location(
    "mask_m641", Path(__file__).resolve().parents[1] / "examples/mask_m641.py")
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


class MaskTests(unittest.TestCase):
    def setUp(self):
        self.roi = np.full((120, 120, 4), [178, 170, 190, 255], np.uint8)
        self.P = np.full((68, 2), (60, 60), np.int32)
        self.P[1:5] = [(5, 5), (115, 5), (115, 115), (5, 115)]
        self.skin = np.full((120, 120), .99, np.float32)
        self.foreign = np.zeros_like(self.skin)
        self.side = np.zeros_like(self.skin)
        self.meta = {}

    def weights(self):
        return trial.skin_weights(self.roi, self.P, 40., self.skin,
                                  self.foreign, self.side, self.meta)

    def test_original_first(self):
        self.roi[:, :, :3] = (192, 170, 169)
        safe, weight = self.weights()
        self.assertEqual(self.meta['color_mode'], 'baseline')
        self.assertNotIn('cool_core', self.meta['areas'])
        self.assertGreater(weight[30, 30], .35)
        self.assertFalse(safe[60, 60])

    def test_cool_guardrails(self):
        self.roi[30, 30, 3] = 254
        self.roi[30, 45, :3] = 220
        self.foreign[30, 60] = .2
        self.skin[30, 75] = .6
        self.side[30, 90] = 1.
        safe, weight = self.weights()
        self.assertEqual(self.meta['color_mode'], 'cool')
        self.assertEqual(self.meta['areas']['usable'], 0)
        for x in (30, 45, 60, 75, 90):
            self.assertFalse(safe[30, x])
        self.assertFalse(safe[60, 60])
        self.assertFalse(np.any(weight[~safe]))
        self.assertGreater(weight[85, 85], .35)

    def test_no_recovery_for_gray_or_uncertain(self):
        self.skin[:] = .88
        self.assertFalse(self.weights()[0].any())
        self.skin[:] = .99
        self.roi[:, :, :3] = 190
        self.assertFalse(self.weights()[0].any())
