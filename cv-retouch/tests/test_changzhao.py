"""Tests use only synthetic images and temporary jobs. Install the local SDK first."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import changzhao as cz
from changzhao.run import execute


class SdkTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.image = np.random.default_rng(3).integers(30, 180, (96, 128, 3), dtype=np.uint8)

    def test_discovery_and_external_import(self):
        self.assertIn("project.step", cz.tools())
        for name in cz.tools():
            self.assertTrue(cz.describe(name)["signature"])
        subprocess.run([sys.executable, "-I", "-B", "-c",
                        "import changzhao as c; assert 'warp' in c.tools()"],
                       cwd=self.base, check=True)

    def test_non_mutating_and_locked(self):
        w = np.zeros((96, 128), np.float32)
        w[:, :64] = 1
        for a in (self.image, self.image.astype(np.uint16) * 257):
            original = a.copy()
            adjusted = cz.apply(a, w, exposure=12)
            self.assertFalse(np.array_equal(adjusted, a))
            np.testing.assert_array_equal(adjusted[:, 70:], a[:, 70:])
            freq = cz.frequency(a, w, low=.3, high=.1)
            np.testing.assert_array_equal(freq[:, 64:], a[:, 64:])
            moves = [dict(start=[.5, .5], end=[.51, .5], radius=.4)]
            lock = w > 0
            warped = cz.warp(a, moves, protect=lock)
            np.testing.assert_array_equal(warped[lock], a[lock])
            self.assertFalse(np.array_equal(warped, a))
            np.testing.assert_array_equal(original, a)
            self.assertEqual(cz.compare(a, adjusted).shape, (96, 256, 3))
        self.assertEqual(w.max(), 1)

    def test_invalid(self):
        for bad in (np.array([[np.nan]]), np.array([[1.1]]), np.ones((4, 4, 3))):
            with self.assertRaises(ValueError):
                cz.mask(bad)
        with self.assertRaises(ValueError):
            cz.apply(self.image, np.ones((1, 1)), exposure=51)
        with self.assertRaises(ValueError):
            cz.warp(self.image, [dict(start=[0, 0], end=[1, 1], radius=.2)])

    def test_png(self):
        for a in (self.image, self.image.astype(np.uint16) * 253):
            path = cz.save(a, self.base / f"{a.dtype}.png")
            with self.assertRaises(FileExistsError):
                cz.save(a, path)
            np.testing.assert_array_equal(cz.load(path, high_precision=a.dtype == np.uint16), a)

    @skipUnless(os.name == "nt", "Windows integrity labels")
    def test_restricted_replay(self):
        with patch.object(cz.project.jobs, "PROJECTS", self.base / "projects"):
            job = cz.project.create("SDK")
            src = cz.save(self.image, self.base / "input.png")
            script = self.base / "test.py"
            script.write_text("import changzhao as c, sys\nc.save(c.load(sys.argv[1]), 'test.png')\n")
            old = execute(job, "first", script, src, [])
            meta = json.loads((old / "round.json").read_text(encoding="utf8"))
            second = execute(job, "again", old / "task.py", src, [], meta)
            np.testing.assert_array_equal(cz.load(second / "result/test.png"), self.image)
            script.write_text("raise AssertionError()")
            with self.assertRaises(ValueError):
                execute(job, "changed", script, src, [], meta)
            self.assertEqual(len(list((job / "work").iterdir())), 2)
