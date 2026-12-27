import importlib.util
import json
from pathlib import Path
import unittest

import cv2 as cv
import numpy as np


spec = importlib.util.spec_from_file_location(
    'spots_m65', Path(__file__).resolve().parents[1]/'examples/spots_m65.py')
spots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spots)


class SpotTests(unittest.TestCase):
    def setUp(self):
        self.im = np.full((96,128,3), (190,154,134), dtype=np.uint8)
        self.weight = np.zeros((96,128), dtype=np.float32)
        self.weight[7:85,10:106] = .65

    def evaluate(self, d=110):
        before = self.im.copy()
        locks = self.weight.copy()
        meta = {}
        delta, confidence = spots.spot_correction(self.im, self.weight, d, meta)
        json.dumps(meta, allow_nan=False)
        for m, limit in ((delta, 6), (confidence, 1)):
            self.assertEqual(m.shape, self.weight.shape)
            self.assertEqual(m.dtype, np.float32)
            self.assertGreaterEqual(m.min(), 0)
            self.assertLessEqual(m.max(), limit)
            self.assertFalse(m[self.weight == 0].any())
        np.testing.assert_array_equal(before, self.im)
        np.testing.assert_array_equal(locks, self.weight)
        return delta, confidence, meta['spots']

    def test_mild_spot_and_single_feather(self):
        cv.circle(self.im, (64,40), 2, (186,137,121), -1)
        delta, confidence, info = self.evaluate()
        self.assertEqual(info['regions'], 1)
        self.assertGreater(delta[40,64], 1.)
        self.assertGreater(confidence[40,64], .4)
        self.assertEqual(delta[30,64], 0.)
        self.weight[self.weight > 0] = 1.
        np.testing.assert_array_equal(self.evaluate()[0], delta)

    def test_ignore_mole_paint_neutral_mark_and_line(self):
        cv.circle(self.im, (29,35), 2, (110,66,46), -1)
        cv.circle(self.im, (52,36), 2, (204,130,120), -1)
        cv.circle(self.im, (75,42), 2, (175,139,119), -1)
        cv.line(self.im, (22,67), (92,58), (186,137,121), 2)
        self.assertFalse(self.evaluate()[0].any())

    def test_lock_veto(self):
        cv.circle(self.im, (64,40), 2, (186,137,121), -1)
        self.weight[40,64] = 0
        self.assertFalse(self.evaluate()[0].any())
        self.weight[:] = 0
        self.assertFalse(self.evaluate()[0].any())

    def test_texture_and_invalid_inputs(self):
        noise = np.random.default_rng(650).integers(-4,5,self.im.shape)
        self.im = (self.im+noise).astype('uint8')
        self.assertFalse(self.evaluate()[0].any())
        with self.assertRaises(ValueError):
            self.evaluate(np.nan)
        self.weight[10,20] = 1.1
        with self.assertRaises(ValueError):
            self.evaluate()
