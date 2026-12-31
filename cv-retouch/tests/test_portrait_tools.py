import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
import changzhao  # noqa: F401 - Initialize legacy script imports.
from portrait_tools import apply, blend


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = np.full((16, 16, 4), 80, np.uint8)
        self.src[6, 6, :3] = 0
        self.src[..., 3] = np.arange(16)
        for name, width in (("m", 3), ("p", 1)):
            m = np.zeros((16, 16), np.uint8)
            m[5:5+width, 5:5+width] = 255
            Image.fromarray(m).save(self.base/(name+".png"))

    def test_local(self):
        for op in ("heal", "clone", "dodge", "burn", "invert", "blur", "unsharp",
                   "high_pass", "grayscale"):
            step = dict(op=op, mask="m.png", protect="p.png")
            if op == "clone":
                step.update(dx=3, dy=0)
            out = apply(self.src, [step], self.base)
            expected = self.src.copy()
            expected[5:8, 5:8, :3] = out[5:8, 5:8, :3]
            expected[5, 5] = self.src[5, 5]
            np.testing.assert_array_equal(out, expected)
            if op in ("clone", "heal"):
                self.assertLessEqual(abs(int(out[6, 6, 0])-80), 4)

    def test_tone(self):
        result = apply(self.src, [dict(op="levels", black=20, white=140, channel="r"),
                                  dict(op="curves", channel="g", points=[[0,0],[80,160],[255,255]]),
                                  dict(op="burn", ev=1, opacity=.5)])
        np.testing.assert_array_equal(result[0, 0], [96,120,60,0])

    def test_modes(self):
        a = np.array([.25])
        for mode, value in zip("normal multiply screen overlay soft_light lighten darken difference".split(),
                               [.5,.125,.625,.25,.25,.5,.25,.25]):
            np.testing.assert_allclose(blend(a, 2*a, mode), value)

    def test_invalid(self):
        for step in [dict(op="heal"), dict(op="clone", mask="m.png", dx=-6, dy=0),
                     dict(op="levels", black=100, white=80), dict(op="blur", radiu=1),
                     dict(op="curves", points=[[1,0],[1,1]]), dict(op="invert", opacity=2)]:
            with self.assertRaises(ValueError):
                apply(self.src, [step], self.base)

    def test_cli(self):
        src = self.base/"src.png"
        dst = self.base/"dst.png"
        recipe = ROOT/"config/portrait_m21.json"
        Image.fromarray(self.src).save(src)
        cmd = [sys.executable, ROOT/"src/scripts/portrait_tools.py", "--input", src,
               "--recipe", recipe, "--out", dst]
        subprocess.run(cmd, check=True)
        with Image.open(dst) as im:
            np.testing.assert_array_equal(np.array(im), apply(self.src, json.loads(recipe.read_text())))
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
