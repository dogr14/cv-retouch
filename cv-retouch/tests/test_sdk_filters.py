"""Synthetic .cube fixtures. No network, source images or review state needed."""
import hashlib
import itertools
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import changzhao as cz


def cube_text(transform=lambda r, g, b: (r, g, b), header=""):
    rows = [f'{r} {g} {b}' for r, g, b in (
        transform(x, y, z) for z, y, x in itertools.product(range(2), repeat=3))]
    return 'TITLE "Test"\n# red first\nLUT_3D_SIZE 2 # size\n' + header + "\n".join(rows) + "\n"


class FilterTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "测试.CUBE"
        self.a = np.array([[[144, 32, 208], [0, 255, 127], [200, 140, 20]]], dtype=np.uint8)

    def write(self, text):
        self.path.write_text(text, encoding="utf-8-sig")
        return self.path

    def test_catalog_discovery_integrity_offline_and_replay(self):
        self.assertIn("filters", cz.tools())
        with patch("socket.socket.connect", side_effect=AssertionError("network access")):
            recipes = cz.filters()
            self.assertEqual(set(recipes), {"almond", "voile", "splice", "sodium", "argent"})
            self.assertEqual(set(recipes), set(cz.describe("grade")["filters"]))
            results = set()
            for name, recipe in recipes.items():
                out, stats = cz.grade(self.a, report=True, **recipe)
                self.assertEqual(stats["lut_size"], 33)
                self.assertEqual(stats["filter"], recipe)
                self.assertEqual(stats["new_clipped"], 0)
                results.add(out.tobytes())
                replay = json.loads(json.dumps(stats))["filter"]
                np.testing.assert_array_equal(cz.grade(self.a, **replay), out)
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    cz.grade(self.a, lut=name, lut_sha256="0"*64)
            self.assertEqual(len(results), len(recipes))
            recipes["almond"]["lut_strength"] = 0
            self.assertGreater(cz.filters()["almond"]["lut_strength"], 0)

    def test_identity_full_precision_and_channel_order(self):
        x = np.arange(65536, dtype=np.uint16).reshape(256, 256)
        a = np.stack([x, 65535-x, x.T], axis=-1)
        for image in (a, self.a):
            path = self.write(cube_text())
            out, stats = cz.grade(image, lut=path, headroom=False, report=True)
            self.assertEqual(stats["changed"], 0)
            self.assertEqual(out.dtype, image.dtype)
            self.assertFalse(np.shares_memory(out, image))
            np.testing.assert_array_equal(out, image)
            self.write(cube_text(lambda r, g, b: (b, r, g)))
            np.testing.assert_array_equal(cz.grade(image, lut=str(path), headroom=False),
                                          image[:, :, [2, 0, 1]])

    def test_tetrahedra_all_six_orders_and_ties(self):
        a = np.array([list(itertools.permutations((15, 95, 150))) +
                      [(75, 75, 125), (255, 255, 255), (0, 0, 0)]], np.uint8)
        # On each tetrahedron these piecewise-linear functions interpolate exactly.
        path = self.write(cube_text(lambda r, g, b: (min(r, g, b), max(r, g), min(g, b))))
        expected = np.stack([a.min(-1), a[:, :, :2].max(-1), a[:, :, 1:].min(-1)], axis=-1)
        np.testing.assert_array_equal(cz.grade(a, lut=path, headroom=False), expected)

    def test_input_domain_and_endpoints(self):
        a = np.array([[[0, 51, 102], [102, 153, 204], [255, 255, 255]]], np.uint8)
        self.write(cube_text(header="DOMAIN_MIN .2 .2 .2\nDOMAIN_MAX .6 .6 .6\n"))
        out = cz.grade(a, lut=self.path, headroom=False)
        np.testing.assert_array_equal(out, [[[0, 0, 128], [128, 255, 255], [255, 255, 255]]])
        self.write(cube_text(header="LUT_3D_INPUT_RANGE .2 .6\n"))
        np.testing.assert_array_equal(cz.grade(a, lut=self.path, headroom=False), out)
        self.write(cube_text(header="DOMAIN_MAX 1 2 4\n"))
        np.testing.assert_array_equal(cz.grade(a, lut=self.path, headroom=False)[0, 2], [255, 128, 64])

    def test_lut_after_steps_then_single_mask_blend(self):
        a = np.full((1, 5, 4), 32, np.uint8)
        a[0, :, 3] = [255, 255, 255, 254, 0]
        before = a.copy()
        path = self.write(cube_text(lambda r, g, b: (1-r, 1-g, 1-b)))
        w = np.array([[.5, 0, 1, 1, 1]], np.float32)
        guard = np.array([[.5, 0, 1, 0, 0]], np.float32)
        steps = [dict(op="curves", points=[[0, 64], [255, 64]])]
        params = dict(weights=w, protect=guard, ev=.5, strength=.5, steps=steps)
        out, stats = cz.grade(a, lut=path, lut_strength=.5, report=True, **params)
        # After the curve, halfway between 64 and 191. Then 1/8 of the way from 32.
        expected = before.copy()
        expected[0, 0, :3] = 44
        np.testing.assert_array_equal(a, before)
        np.testing.assert_array_equal(out, expected)
        self.assertEqual(stats["selected"], 1)
        np.testing.assert_array_equal(cz.grade(a, lut=path, lut_strength=0, **params),
                                      cz.grade(a, **params))

    def test_pinned_local_replay_and_headroom(self):
        path = self.write(cube_text(lambda r, g, b: (0, 1, .5)))
        guarded, stats = cz.grade(self.a, lut=path, lut_strength=1, report=True)
        recipe = json.loads(json.dumps(stats["filter"]))
        self.assertEqual(recipe["lut_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        np.testing.assert_array_equal(guarded[0, 0], [1, 254, 128])
        np.testing.assert_array_equal(cz.grade(self.a, **recipe), guarded)
        _, stats = cz.grade(self.a, headroom=False, report=True, **recipe)
        self.assertEqual(stats["new_clipped"], 2)
        self.write(cube_text())
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            cz.grade(self.a, **recipe)
        np.testing.assert_array_equal(cz.grade(self.a, lut=path), self.a)

    def test_reject_bad_controls_and_inputs(self):
        for bad in ({"lut": 1}, {"lut": "typo"}, {"lut": "https://example.org/x.cube"},
                    {"lut": self.path}, {"lut_strength": .3}, {"lut_sha256": "xyz"},
                    *[{"lut": "voile", "lut_strength": v} for v in [True, -.1, 2, float("nan")]]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cz.grade(self.a, **bad)
        s = cube_text()
        for bad in ("", s.replace("SIZE 2", "SIZE 66"), s.replace("SIZE 2", "SIZE 1"),
                    s.replace("LUT_3D_SIZE", "LUT_1D_SIZE"), "LUT_3D_SIZE 2\n" + s,
                    "LUT_1D_SIZE 2\n" + s, "DOMAIN_MAX 0 1 1\n" + s, "DOMAIN_MIN inf 0 0\n" + s,
                    "LUT_3D_INPUT_RANGE 0 1\nDOMAIN_MIN 0 0 0\n" + s,
                    "BAD_KEY 1\n" + s, s + "1 1 1\n", s[:-6], s + "1 2\n",
                    s.replace("1 1 1", "nan 1 1"), s.replace("1 1 1", "inf 1 1")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cz.grade(self.a, lut=self.write(bad))
        with patch("changzhao._cube._MAX_BYTES", 32), self.assertRaisesRegex(ValueError, "MiB"):
            cz.grade(self.a, lut=self.write(s))
