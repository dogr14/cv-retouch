import importlib.util
import json
from pathlib import Path
import unittest

import numpy as np


spec = importlib.util.spec_from_file_location(
    "detail_m643", Path(__file__).resolve().parents[1] / "examples/detail_m643.py")
detail = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detail)


class DetailTests(unittest.TestCase):
    def setUp(self):
        self.roi = np.full((120, 160, 4), [189, 153, 150, 255], np.uint8)
        self.skin = np.ones((120, 160), bool)

    def test_dark_and_bright_lines_paint_and_glint(self):
        self.roi[22:90, 24, :3] = 95
        self.roi[22:90, 41, :3] = 235
        self.roi[50:80, 60:90, :3] = (235, 98, 158)
        self.roi[60, 120, :3] = 255
        original = self.roi.copy()
        meta = {}
        result = detail.detail_guards(self.roi, 80., self.skin, meta)
        json.dumps(meta, allow_nan=False)
        self.assertTrue(result["strands"][60, 24])
        self.assertTrue(result["strands"][60, 41])
        self.assertTrue(result["pigment"][66, 76])
        self.assertTrue(result["glints"][60, 120])
        self.assertFalse(any(mask[8, 8] for mask in result.values()))
        np.testing.assert_array_equal(original, self.roi)

    def test_texture_and_cool_light(self):
        noise = np.random.default_rng(643).integers(-6, 7, size=(120, 160, 3))
        pixels = ([149, 168, 202] + noise).astype(np.uint8)
        masks = detail.detail_guards(pixels, 60., self.skin, {})
        self.assertFalse(any(mask.any() for mask in masks.values()))

    def test_empty_and_partially_transparent(self):
        self.roi[30, 45] = (255, 255, 255, 254)
        self.roi[60, 90] = (255, 255, 255, 255)
        self.skin[60, 90] = False
        for base in (self.skin, np.zeros_like(self.skin)):
            for mask in detail.detail_guards(self.roi, 60., base, {}).values():
                self.assertEqual(mask.dtype, bool)
                self.assertFalse(mask[30, 45])
                self.assertFalse(mask[60, 90])

    def test_invalid_scale(self):
        with self.assertRaises(ValueError):
            detail.detail_guards(self.roi, np.nan, self.skin, {})
