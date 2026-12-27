"""Reference fitting is an offline analysis step. No personal photos or job state."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import changzhao as cz


def chart():
    x = np.arange(256, dtype=np.uint8)
    a = np.tile(x[None, :, None], (12, 1, 3))
    a[6:] = np.random.default_rng(27).integers(0, 256, a[6:].shape, dtype=np.uint8)
    return a


class MatchTests(TestCase):
    @skipUnless(os.name == "nt", "Windows restricted runner")
    def test_external_reference_with_pinned_hash_and_export(self):
        from changzhao.run import digest, execute
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            script = Path(__file__).resolve().parents[1] / "examples/agent_match.py"
            source = cz.save(chart(), root / "source.png")
            ref = np.tile(np.arange(44, 217, dtype=np.uint8)[None, :, None], (42, 1, 3))
            target = cz.save(ref, root / "target.png")
            pin = digest(target)
            with patch.object(cz.project.jobs, "PROJECTS", root / "projects"):
                job = cz.project.create("match")
                out = execute(job, "fit", script, source, [
                    "--reference", str(target), "--reference-sha256", pin,
                    "--export", "--high-precision", "--no-filters"]) / "result"
            info = json.loads((out / "match.json").read_text(encoding="utf8"))
            self.assertEqual(info["reference_sha256"], digest(target))
            self.assertTrue(info["replay_identical"])
            self.assertTrue((out / "match.jpg").is_file())
            recipe = json.loads((out / "recipe.json").read_text(encoding="utf8"))
            expected = cz.grade(cz.load(source, high_precision=True), **recipe)
            np.testing.assert_array_equal(cz.load(out / "match.png", high_precision=True), expected)

    def test_discovery_identity_and_no_mutation(self):
        self.assertIn("match", cz.tools())
        self.assertIn("reference_weights", cz.describe("match")["signature"])
        for dtype in (np.uint8, np.uint16):
            a = chart().astype(dtype) * (257 if dtype == np.uint16 else 1)
            original = a.copy()
            with patch("changzhao.matching.load_cube", side_effect=AssertionError()):
                recipe, info = cz.match(a, a.copy(), report=True)
            self.assertEqual(recipe, {})
            self.assertEqual(info["distance_before"], 0)
            self.assertEqual(info["trials"], 1)
            np.testing.assert_array_equal(a, original)
            np.testing.assert_array_equal(cz.grade(a, **recipe), original)

    def test_offline_exact_bundled_look_and_json(self):
        a = chart()
        for name in ("sodium", "argent"):
            target = cz.grade(a, **cz.filters()[name])
            with patch("socket.socket.connect", side_effect=AssertionError()):
                recipe, info = cz.match(a, target, report=True)
            self.assertEqual(recipe, cz.filters()[name])
            self.assertEqual(info["distance_after"], 0)
            self.assertGreater(info["distance_before"], 0)
            self.assertIn("adjustments", info["best_distance_by_family"])
            saved = json.loads(json.dumps(recipe, allow_nan=False))
            np.testing.assert_array_equal(cz.grade(a, **saved), target)
            json.dumps(info, allow_nan=False)

    def test_different_content_size_and_precision(self):
        a = chart()
        # A different arrangement, two copies and 16-bit reference pixels.
        ref = np.tile(cz.grade(a, ev=.36, saturation=-10)[::-1, ::-1], (2, 1, 1))
        ref = ref.astype(np.uint16) * 257
        before = ref.copy()
        with patch("changzhao.matching.filters", side_effect=AssertionError()):
            recipe, stats = cz.match(a, ref, use_filters=False, report=True)
        self.assertNotIn("lut", recipe)
        self.assertIn("steps", recipe)
        self.assertLess(stats["distance_after"], stats["distance_before"])
        self.assertEqual(recipe, cz.match(a, ref, use_filters=False))
        np.testing.assert_array_equal(ref, before)
        for op in recipe["steps"]:
            if op["op"] == "curves":
                self.assertTrue(np.all(np.diff([y for _, y in op["points"]]) > 0))
        result, report = cz.grade(a.astype(np.uint16)*257, report=True, **recipe)
        self.assertEqual(result.dtype, np.uint16)
        self.assertTrue((result % 257 != 0).any())
        self.assertEqual(report["new_clipped"], 0)

    def test_sampled_result_matches_grade_and_combo_improves_over_no_lut(self):
        from style_curves import signature
        a = np.tile(np.arange(256, dtype=np.uint8)[None, :, None], (4, 1, 3))
        target = cz.grade(a, lut="sodium", lut_strength=.85, steps=[
            dict(op="curves", points=[[0, 0], [64, 75], [128, 137], [192, 196], [255, 255]])])
        recipe, fit = cz.match(a, target, report=True)
        self.assertLess(fit["distance_after"], fit["best_distance_by_family"]["adjustments"])
        self.assertIn("lut_sha256", recipe)
        self.assertIn("steps", recipe)
        actual = cz.grade(a, **recipe)
        self.assertEqual(signature(actual.reshape(-1, 3), extended=True), fit["matched"])

    def test_sparse_selection_protection_and_alpha(self):
        a = np.full((550, 560, 4), 255, np.uint8)
        a[:, :, :3] = [95, 90, 95]
        a[0, 0, 3] = 254
        a[1, 0, 3] = 0
        select = np.zeros(a.shape[:2], bool)
        select[:3, 0] = True
        select[-1, -1] = True
        protect = np.zeros_like(select)
        protect[2, 0] = True
        ref = np.full((1, 3, 4), 255, np.uint8)
        ref[0, 0, :3] = 145
        ref[0, 2, 3] = 125
        params = dict(weights=select, protect=protect,
                      reference_weights=np.array([[1., 0., 1.]], np.float32))
        recipe, fit = cz.match(a, ref, report=True, **params)
        self.assertEqual(fit["samples"], dict(source=1, reference=1))
        self.assertIn("few_samples", fit["warnings"])
        self.assertNotIn("lut", recipe)
        self.assertEqual(recipe, cz.match(a[-1:, -1:], ref[:, :1]))
        out = cz.grade(a, select, protect=protect, **recipe)
        self.assertTrue(np.any(a[-1, -1] != out[-1, -1]))
        self.assertEqual(np.count_nonzero(np.any(out != a, axis=2)), 1)
        np.testing.assert_array_equal(out[:, :, 3], a[:, :, 3])

    def test_soft_weights_and_bounded_repeatable_samples(self):
        a = np.full((200, 200, 3), 160, np.uint8)
        a[:, :100] = 38
        w = np.full(a.shape[:2], .03, np.float32)
        w[:, :100] = 1
        recipe, info = cz.match(a, a, w, reference_weights=w, report=True)
        self.assertEqual(recipe, {})
        self.assertLess(info["source"]["L50"], 20)
        self.assertLessEqual(info["samples"]["source"], 8192)
        self.assertEqual(info, cz.match(a, a, w, reference_weights=w, report=True)[1])
        self.assertGreater(cz.match(a, a, protect=w, reference_weights=1-w,
                                    report=True)[1]["source"]["L50"], 60)

    def test_reject_bad_shapes_types_empty_regions(self):
        a = chart()
        for options in [dict(weights=np.zeros(a.shape[:2], bool)),
                        dict(reference_weights=np.full(a.shape[:2], np.nan)),
                        dict(protect=np.ones(a.shape[:2], bool)),
                        dict(protect=np.zeros((1, 2), bool)),
                        dict(use_filters=1), dict(report="yes")]:
            with self.assertRaises(ValueError):
                cz.match(a, a, **options)
        for b in (np.zeros((1, 10, 4), np.uint16), a.astype(float), a[:, :, :2]):
            with self.assertRaises(ValueError):
                cz.match(a, b)
