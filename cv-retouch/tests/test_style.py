"""Synthetic unit/CLI coverage, no GPU or network needed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
import changzhao  # noqa: F401 - Initialize legacy script imports.
from style_core import (analyze, candidates, fit, make_profile, paired_check,
                        render, sampled, validate_style, np, safe_clip)
from studio import read

EXAMPLE = ROOT/"docs/style-learning-v02"


class StyleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.original = self.folder/"原片.png"
        self.reference = self.folder/"target.png"
        self.settings = read(EXAMPLE/"direct.settings.json")
        self.profile = read(EXAMPLE/"style.profile.json")
        self.pixels = np.random.default_rng(9).integers(40,195,(96,128,4),dtype=np.uint8)
        self.pixels[:,:,3] = 255
        self.pixels[:5,:,3] = 0
        self.pixels[5,:,3] = 128
        Image.fromarray(self.pixels).save(self.original)
        Image.fromarray(render(self.pixels,self.settings)).save(self.reference)

    def run_cli(self,script,*args,ok=True):
        result = subprocess.run([sys.executable,"-B",str(ROOT/"src"/"scripts"/script),*map(str,args)],
                                capture_output=True,timeout=60)
        self.assertEqual(result.returncode==0,ok,(result.stdout,result.stderr))
        data = json.loads(result.stdout)
        self.assertIs(data["ok"],ok)
        return data

    def test_alpha_and_statistics(self):
        a = sampled(self.pixels)[0]
        alt = self.pixels.copy()
        alt[:6,:,:3] = 255
        self.assertEqual(a,sampled(alt)[0])
        self.assertEqual(a["regions"]["global"]["count"],90*128)
        with self.assertRaisesRegex(ValueError,"opaque"):
            sampled(alt[:6])
        self.assertFalse(safe_clip({"white":.01},{"white":.05}))

    def test_lock_range_grid_and_budget(self):
        for changes in ([{"warp.moves":0}],[{"color.ev":1}],[{"color.ev":.01}],
                        [{"color.ev":True}],[{"strength":float("nan")}],
                        [{"strength":.6}],[{"color.ev":.05}]*12):
            with self.assertRaises(ValueError):
                candidates(self.profile,self.settings,changes)
        jobs = candidates(self.profile,self.settings,[{"color.ev":.05},{"strength":.4}])
        self.assertEqual(jobs[2][2]["color"]["ev"],0)
        self.assertEqual(jobs[0][2]["strength"],.6)
        with self.assertRaises(ValueError):
            validate_style(self.profile,dict(self.settings,plan={"face":{}}))
        profile = make_profile("a",self.settings,"test",{})
        with self.assertRaisesRegex(ValueError,"digest"):
            validate_style(profile,dict(self.settings,strength=.5))

    def test_same_and_different_sources(self):
        a = analyze(self.original)
        b = analyze(self.reference)
        cfg,log,idx = fit(a,b,paired=True)
        self.assertLess(log[idx]["loss"],log[0]["loss"]*.35)
        self.assertEqual(cfg["plan"],{})
        _,log,idx = fit(a,b)
        self.assertLess(log[idx]["loss"],log[0]["loss"])
        with self.assertRaisesRegex(ValueError,"region"):
            fit(a,b,regions=["face_skin"])
        Image.fromarray(self.pixels[:,::-1]).save(self.reference)
        with self.assertRaisesRegex(ValueError,"structure"):
            paired_check(a,analyze(self.reference))
        Image.fromarray(self.pixels[10:]).save(self.reference)
        with self.assertRaisesRegex(ValueError,"dimensions"):
            paired_check(a,analyze(self.reference))

    def test_cli_portable_replay(self):
        style = self.folder/"profile"
        out = self.folder/"transfer"
        replay = self.folder/"replay"
        self.run_cli("style.py","fit","--input",self.original,"--reference",self.reference,
                     "--name","测试","--paired","--controlled","--out",style)
        other = self.folder/"other.png"
        Image.fromarray(self.pixels[:,20:]).save(other)
        params = ["apply","--input",other,"--profile",style/"style.profile.json","--full","--out",out]
        result = self.run_cli("style.py",*params)
        self.assertIn("center",result["trials"])
        self.assertEqual(len(read(out/"retouch.ipynb")["cells"]),8)
        self.assertEqual(len((out/"events.jsonl").read_text(encoding="utf-8").splitlines()),7)
        recipe = out/"center/recipe.json"
        self.assertNotIn("parts",read(recipe)["base"])
        self.assertEqual(read(recipe)["base"]["source"]["width"],108)
        self.assertEqual(read(recipe)["base"]["warp"]["moves"],[])
        self.run_cli("studio.py","--input",other,"--recipe",recipe,"--out",replay)
        with Image.open(out/"center/retouched.png") as first, Image.open(replay/"retouched.png") as second:
            np.testing.assert_array_equal(np.asarray(first),np.asarray(second))
            np.testing.assert_array_equal(np.asarray(first)[:,:,3],self.pixels[:,20:,3])
        self.run_cli("style.py",*params,ok=False)
        self.run_cli("studio.py","--input",self.original,"--recipe",recipe,
                     "--out",self.folder/"wrong",ok=False)

    def test_bad_request_not_published(self):
        out = self.folder/"bad"
        bad = self.folder/"bad.json"
        bad.write_text('{"candidates":[{"color.contrast":1}]}')
        result = self.run_cli("style.py","apply","--input",self.original,
                              "--profile",EXAMPLE/"style.profile.json","--trials",bad,"--out",out,ok=False)
        self.assertIn("locked",result["error"])
        self.assertFalse(out.exists())


if __name__=="__main__":
    unittest.main()
