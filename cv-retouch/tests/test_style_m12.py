"""M1.2 CPU regression checks. Segmentation is stubbed only in the CLI test."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import style_m12 as cli
import style_curves as curves
from style_curves import ZERO, np, render, tone, lut, consensus, goals, signature


class CurveTests(TestCase):
    def setUp(self):
        self.profile = dict(schema=curves.SCHEMA,engine=curves.VERSION,skin={},
                            ambient=dict(ZERO,r64=18,light_blue=-10,saturation=4))
        self.rgb = np.random.default_rng(7).integers(12,230,(300,300,3),dtype=np.uint8)
        ids = np.ones((1024,1024),np.uint8)
        ids[:,:512]=3
        weight = np.full_like(ids,255)
        weight[:256]=0
        self.maps = ids,weight

    def test_monotone_identity_and_bounds(self):
        pixels = self.rgb.reshape(-1,3)
        w = np.full(len(pixels),255,np.uint8)
        np.testing.assert_array_equal(tone(pixels,w,ZERO),pixels)
        table = lut(dict(ZERO,r64=24,r128=-24,g128=24,g192=-24))
        self.assertTrue(np.all(np.diff(table,axis=0)>0))
        np.testing.assert_array_equal(table[[0,-1]],[[0]*3,[255]*3])
        for patch_values in ({"r64":25},{"r64":True},{"r64":1.1},{"bogus":1}):
            with self.assertRaises(ValueError):
                cli.apply_edits(self.profile,patch_values)
        self.assertEqual(cli.apply_edits(self.profile,{"g64":-1})["ambient"]["g64"],-1)

    def test_split_tones_and_neutral_evidence(self):
        rgb = np.array([[0]*3,[64]*3,[192]*3,[255]*3],np.uint8)
        graded = tone(rgb,np.full(4,255,np.uint8),dict(ZERO,shadow_red=14,light_red=-14))
        self.assertGreater(graded[1,0],64)
        self.assertLess(graded[2,0],192)
        np.testing.assert_array_equal(graded[[0,3]],rgb[[0,3]])
        red = np.tile(np.array([[200,10,25]],np.uint8),(100,1))
        self.assertNotIn("dark_a",signature(red))
        self.assertNotIn("bright_b",signature(red))

    def test_skin_alpha_guard_and_roi(self):
        img = np.dstack([self.rgb,np.full((300,300),255,np.uint8)])
        img[220:250,:,3]=127
        img[250:,:,3]=0
        changed = render(img,self.maps,self.profile)
        np.testing.assert_array_equal(changed[:,:150],img[:,:150])
        np.testing.assert_array_equal(changed[:75],img[:75])
        np.testing.assert_array_equal(changed[220:],img[220:])
        self.assertTrue(np.any(changed!=img))
        np.testing.assert_array_equal(changed[40:280,42:211],
                                      render(img,self.maps,self.profile,(42,40,211,280)))

    def test_consensus_weighting_and_missing_regions(self):
        works = [{"ambient":dict(n=n,L50=l)} for n,l in ((80,25),(180,27),(50000,95))]
        works[0]["face_skin"] = dict(n=100,L50=45)
        works[0]["ambient"]["bright_a"]=4
        pooled = consensus(works)
        self.assertEqual(consensus(works[::-1]),pooled)
        self.assertNotIn("face_skin",pooled)
        self.assertNotIn("bright_a",pooled["ambient"]["median"])
        self.assertEqual(pooled["ambient"]["median"]["L50"],27)
        target = goals({"L50":50},pooled["ambient"])
        single = goals({"L50":50},consensus([works[1]])["ambient"])
        self.assertTrue(single["L50"][0]<target["L50"][0]<50)
        work = dict(source={"sha256":"same"},features=works[0])
        with self.assertRaisesRegex(ValueError,"duplicate"):
            cli.build_style([work,work])

    def test_optimization_is_repeatable(self):
        src = np.tile(np.arange(40,190,dtype=np.uint8)[:,None],(2,3))
        ref = consensus([{"ambient":signature(src+10)}])["ambient"]
        samples = src,np.full(len(src),255,np.uint8)
        params,report,log = curves.search(samples,ref)
        self.assertLess(report["selected"]["score"],report["initial"]["score"])
        self.assertEqual(params,curves.search(samples,ref)[0])
        self.assertEqual(log[0]["parameters"],ZERO)
        self.assertEqual(curves.search(samples,consensus([{"ambient":signature(src)}])["ambient"])[0],ZERO)

    def test_seed_neighborhood(self):
        rgb = self.rgb[0]
        src = rgb,np.full(len(rgb),255,np.uint8)
        ref = consensus([{"ambient":signature(rgb+12)}])["ambient"]
        self.profile["ambient"]["b64"] = 23
        _,report,rows = curves.search(src,ref,self.profile,3)
        self.assertEqual(report["bounds"]["b64"],[20,24])
        for row in rows:
            for k,v in row["parameters"].items():
                self.assertLessEqual(abs(v-self.profile["ambient"][k]),3)
        fixed,_,rows = curves.search(src,ref,self.profile,0)
        self.assertEqual(fixed,self.profile["ambient"])
        self.assertEqual(len(rows),1)
        for seed,radius in ((None,1),(self.profile,-1),(self.profile,49)):
            with self.assertRaises(ValueError):
                curves.search(src,ref,seed,radius)

    def test_extract_fit_and_replay(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            original,ref = root/"original.png",root/"reference.png"
            Image.fromarray(self.rgb).save(original)
            Image.fromarray(self.rgb+7).save(ref)
            args = SimpleNamespace(command="extract",out=root/"common",reference=[ref],gpu="stub")
            with patch.object(cli,"segment",return_value=(self.maps,{"face_guard":"landmarks"})) as stub:
                cli.main(args)
                args.command,args.input,args.out,args.full = "fit",original,root/"fit",True
                args.style = root/"common/style.json"
                self.assertTrue(cli.main(args)["full_written"])
                self.assertEqual(stub.call_count,2)
            self.assertEqual(len(cli.read(args.out/"retouch.ipynb")["cells"]),8)
            args.recipe = args.out/"recipe.json"
            args.command,args.out = "replay",root/"replay"
            with patch.object(cli,"segment",side_effect=AssertionError("GPU used")):
                self.assertTrue(cli.main(args)["full_written"])
            np.testing.assert_array_equal(cli.load(root/"fit/retouched.png",False),
                                          cli.load(root/"replay/retouched.png",False))
            with self.assertRaisesRegex(ValueError,"already exists"):
                cli.main(args)
            data = cli.read(args.recipe)
            data["profile"]["ambient"]["b128"] = 1 if not data["profile"]["ambient"]["b128"] else 0
            cli.write_json(args.recipe,data)
            args.out = root/"tampered"
            with self.assertRaisesRegex(ValueError,"profile mismatch"):
                cli.main(args)
            self.assertFalse(args.out.exists())
