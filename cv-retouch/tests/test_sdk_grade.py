"""Native-mask grading and legacy parity. No desk or user data needed."""
from pathlib import Path
import json
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import changzhao as cz
import color_ops
import retouch_core


def ramp(dtype):
    return np.repeat(np.arange(256, dtype=dtype)[None, :, None], 3, axis=2)


class GradeTests(unittest.TestCase):
    def test_recipes_independent_and_discoverable(self):
        looks = cz.looks()
        self.assertEqual(set(looks), {"natural", "celadon", "amber"})
        self.assertIn("grade", cz.tools())
        self.assertIn("looks", cz.tools())
        self.assertEqual(set(cz.describe("grade")["steps"]["operations"]), set(color_ops.SPECS))
        a = ramp(np.uint8)
        for settings in looks.values():
            result, stats = cz.grade(a, report=True, **settings)
            self.assertTrue(stats["changed"])
            self.assertEqual(stats["new_clipped"], 0)
            json.dumps(stats)
            np.testing.assert_array_equal(result, cz.grade(a, **json.loads(json.dumps(settings))))
        looks["amber"]["steps"].clear()
        self.assertTrue(cz.looks()["amber"]["steps"])

    def test_native_single_pixel_selection_and_alpha(self):
        for dtype in (np.uint8, np.uint16):
            peak = np.iinfo(dtype).max
            im = np.full((269, 1543, 4), peak // 3, dtype)
            im[:, :, 3] = peak
            im[256, 1112, 3] = peak - 1
            im[256, 1113, 3] = 0
            before = im.copy()
            selection = np.zeros(im.shape[:2], np.uint8)
            selection[256, 1110:1114] = 255
            lock = np.zeros_like(selection, bool)
            lock[256, 1111] = True
            result, stats = cz.grade(im, selection, protect=lock, ev=.45, report=True)
            np.testing.assert_array_equal(im, before)
            np.testing.assert_array_equal(result[:, :, 3], im[:, :, 3])
            self.assertEqual(stats["selected"], 1)
            self.assertEqual(stats["changed"], 1)
            self.assertTrue(result[256, 1110, 0] > im[256, 1110, 0])
            self.assertEqual(np.count_nonzero(np.any(result != im, axis=2)), 1)

    def test_strength_times_selection_times_inverse_protection(self):
        a = np.full((2, 5, 3), 40, np.uint8)
        steps = [dict(op="curves", points=[[0, 96], [255, 96]])]
        mask = np.full((2, 5), .5, np.float32)
        out = cz.grade(a, mask, protect=mask, steps=steps, strength=.5)
        np.testing.assert_array_equal(out, np.full_like(a, 47))
        zero, stats = cz.grade(a, strength=0, report=True, **cz.looks()["celadon"])
        self.assertEqual(stats["changed"], 0)
        np.testing.assert_array_equal(zero, a)
        self.assertFalse(np.shares_memory(a, zero))

    def test_exposure_headroom_and_real_endpoint_counts(self):
        a = ramp(np.uint8)
        hard, clipped = cz.grade(a, ev=1, headroom=False, report=True)
        soft, guarded = cz.grade(a, ev=1, report=True)
        self.assertGreater(clipped["new_white"], 50)
        self.assertEqual(clipped["new_white"], np.count_nonzero(hard[0, :-1, 0] == 255))
        self.assertEqual(guarded["new_clipped"], 0)
        self.assertTrue(np.all(np.diff(soft[0, :, 0].astype(int)) >= 0))
        self.assertGreater(len(np.unique(soft[0, 200:, 0])), len(np.unique(hard[0, 200:, 0])))
        self.assertEqual(soft[0, 100, 0], hard[0, 100, 0])
        _, dark = cz.grade(a, contrast=90, report=True, headroom=False)
        self.assertGreater(dark["new_black"], 0)

    def test_sixteen_bit_gates_and_endpoint_guard(self):
        rgb = np.array([[[1, 2, 3], [45000, 45000, 45000], [65534, 65533, 65532]]], np.uint16)
        np.testing.assert_array_equal(cz.grade(rgb), rgb)
        curve = [dict(op="curves", points=[[0, 255], [255, 255]])]
        out, report = cz.grade(rgb, steps=curve, report=True)
        self.assertEqual(report["new_clipped"], 0)
        np.testing.assert_array_equal(out, np.full_like(rgb, 65534))
        self.assertEqual(cz.grade(rgb, steps=curve, headroom=False, report=True)[1]["new_white"], 3)
        real = np.full((1, 2, 3), 30000, np.uint16)
        real[0, 1] += 45
        self.assertTrue(np.all(np.diff(cz.grade(real, ev=.15).astype(int), axis=1) > 0))

    def test_basic_and_color2_parity_when_guard_disabled(self):
        params = dict(ev=.12, shadows=12, highlights=-4, warmth=-7, tint=2,
                      contrast=8, saturation=4)
        steps = json.loads((Path(__file__).resolve().parents[1] /
                            "config/agent_color_m26.json").read_text())["steps"]
        for dtype in (np.uint8, np.uint16):
            a = np.random.default_rng(71).integers(0, np.iinfo(dtype).max, (410, 90, 3), dtype=dtype)
            ref = a.copy()
            retouch_core.grade(ref, params)
            np.testing.assert_array_equal(cz.grade(a, headroom=False, **params), ref)
            ref = a.copy()
            color_ops.apply(ref, np.full((1024,1024),255,np.uint8),
                            dict(color=color_ops.VERSION, steps=steps))
            np.testing.assert_array_equal(cz.grade(a, steps=steps, headroom=False), ref)

    def test_luma_uses_input_even_after_exposure(self):
        a = ramp(np.uint8)
        step = dict(op="curves", points=[[0, 10], [255, 10]], luma=dict(low=80, high=95))
        out = cz.grade(a, ev=1, steps=[step])
        expected = cz.grade(a, ev=1)
        expected[:, 80:96] = 10
        np.testing.assert_array_equal(out, expected)

    def test_reject_invalid_settings_and_masks(self):
        a = ramp(np.uint8)
        for options in (dict(steps=[]), dict(steps=[{"op":"typo"}]), dict(strength=1.1),
                        dict(ev=4), dict(contrast=True), dict(warmth=float("nan")),
                        dict(protect=np.ones((2,2))), dict(weights=np.full((1,256), -1.0)),
                        dict(headroom="false"), dict(report=1)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                cz.grade(a, **options)
