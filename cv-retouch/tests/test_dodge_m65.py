from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import unittest

import numpy as np

spec = spec_from_file_location('dodge', Path(__file__).resolve().parents[1] /
                               'examples/dodge_m65.py')
dodge = module_from_spec(spec)
spec.loader.exec_module(dodge)


class DodgeTests(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((230, 280, 3), 155, np.uint8)
        self.weight = np.zeros(self.rgb.shape[:2], np.float32)
        self.weight[10:-10, 10:-10] = 1
        self.p = np.zeros((68, 2), np.float32)
        self.p[36:42] = (90, 60)
        self.p[42:48] = (190, 60)
        self.p[8] = (140, 212)
        self.p[[31, 35, 48, 54]] = [(120, 115), (160, 115), (112, 155), (168, 155)]

    def run_trial(self):
        meta = {}
        result = dodge.dodge_burn(self.rgb, self.weight, 100, self.p, meta)
        json.dumps(meta, allow_nan=False)
        for array in result:
            self.assertEqual(array.dtype, np.float32)
            self.assertEqual(array.shape, self.weight.shape)
            self.assertTrue(np.isfinite(array).all())
            self.assertFalse(array[self.weight == 0].any())
        return result

    def test_anatomic_regions_and_flat_skin(self):
        delta, under, folds = self.run_trial()
        self.assertFalse(delta.any())
        self.assertGreater(under[86, 93], .95)
        self.assertGreater(under[86, 187], .95)
        self.assertGreater(folds[139, 103], .95)
        self.assertGreater(folds[139, 177], .95)
        self.assertEqual(under[60, 90], 0)
        self.assertEqual(folds[139, 140], 0)

    def test_local_response_and_preservation(self):
        self.rgb[81:92, 88:99] = 138
        self.rgb[81:92, 182:193] = 173
        self.rgb[135:144, 98:109] = 141
        originals = [a.copy() for a in (self.rgb, self.weight, self.p)]
        delta, _, _ = self.run_trial()
        self.assertGreater(delta[86, 93], 3.)
        self.assertGreater(delta[139, 103], 3.)
        self.assertLess(delta[86, 187], -1.)
        self.assertGreaterEqual(delta.min(), -5.)
        self.assertLessEqual(delta.max(), 8.)
        for actual, expected in zip((self.rgb,self.weight,self.p), originals):
            np.testing.assert_array_equal(actual, expected)

    def test_excluded_pixels_have_no_influence(self):
        self.weight[:, 131:145] = 0.
        self.rgb[:, 131:145] = 0
        a = self.run_trial()
        self.rgb[:, 131:145] = 255
        for before, after in zip(a, self.run_trial()):
            np.testing.assert_array_equal(before, after)

    def test_empty_and_invalid(self):
        self.weight[:] = 0
        for output in self.run_trial():
            self.assertFalse(output.any())
        self.p[1, 0] = np.nan
        with self.assertRaises(ValueError):
            self.run_trial()

    def test_strong_edge_veto_and_degenerate_geometry(self):
        self.p[:] = 0
        self.rgb[:, :140] = 23
        delta, under, folds = self.run_trial()
        self.assertEqual(delta[86, 138], 0)
        self.assertFalse(under.any())
        self.assertFalse(folds.any())
