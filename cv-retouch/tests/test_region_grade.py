"""Local M1.1 tests: no GPU, original photos or network needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
import changzhao  # noqa: F401 - Initialize legacy script imports.
import style_m11 as cli
from region_grade import (adjust, angle_delta, features, make_goal, masks, measure, np,
                          optimize, render, samples, validate_params, ZERO)


class RegionalTests(TestCase):
    def setUp(self):
        self.img = np.random.default_rng(67).integers(35,205,(381,479,4),dtype=np.uint8)
        self.img[:,:,3]=255
        self.img[:20,:,3]=0
        self.img[-10:,:,3]=128
        self.labels = np.full((256,256),3,dtype=np.uint8)
        self.labels[:,128:]=4
        self.maps = masks(self.labels)
        self.params = {"clothes":dict(ZERO,hue=6,saturation=-6,lightness=4,shadows=2)}

    def test_isolation_crop_and_alpha(self):
        result = render(self.img,self.maps,self.params)
        np.testing.assert_array_equal(result[:,:239],self.img[:,:239])
        np.testing.assert_array_equal(result[:,:,3],self.img[:,:,3])
        np.testing.assert_array_equal(result[:20],self.img[:20])
        np.testing.assert_array_equal(result[-10:],self.img[-10:])
        self.assertTrue((result!=self.img).any())
        crop = render(self.img,self.maps,self.params,(156,97,401,371))
        np.testing.assert_array_equal(crop,result[97:371,156:401])
        np.testing.assert_array_equal(render(self.img,self.maps,{"clothes":ZERO}),self.img)

    def test_feather_and_protection(self):
        self.assertTrue((self.maps[1][:,511:513]==0).all())
        self.assertTrue(np.any((self.maps[1]>0)&(self.maps[1]<255)))
        _,weight = masks(self.labels, np.full((68,2),.25))
        self.assertEqual(weight[256,256],0)
        rgb = np.array([[239,28,39],[105,120,129]],np.uint8)
        altered = adjust(rgb,dict(ZERO,lightness=4),np.array([255,0]),skin=True)
        np.testing.assert_array_equal(altered,rgb)

    def test_safety_limits(self):
        for bad in ({"face_skin":dict(ZERO,hue=1)},{"body_skin":dict(ZERO,lightness=5)},
                    {"clothes":dict(ZERO,saturation=3)},{"extra":ZERO},
                    {"hair":dict(ZERO,shadows=float("nan"))}):
            with self.assertRaises(ValueError):
                validate_params(bad)
        self.assertEqual(angle_delta(-179,179),2)
        base = features(samples(self.img,self.maps)["face_skin"][0])
        dark = dict(base,L50=23,white=.3)
        goal,warnings = make_goal("face_skin",base,dark)
        self.assertIn("ambiguous_skin_lighting",warnings)
        self.assertEqual(goal["L50"][0],base["L50"])
        self.assertEqual(set(measure(dark,base,goal,True)["guards"]),{"clipping","skin_drift"})

    def test_optimiser_and_background(self):
        src = samples(self.img,self.maps)
        ref = self.img.copy()
        ref[:,245:,:3] += 30
        other = samples(ref,self.maps)
        for region in ("clothes","face_skin"):
            chosen,report,log = optimize(region,src[region],other[region])
            self.assertFalse(report["selected"]["guards"])
            self.assertEqual(log[0]["parameters"],ZERO)
            if region=="face_skin":
                self.assertEqual(chosen,ZERO)
            else:
                self.assertLess(report["selected"]["score"],report["initial"]["score"])
                self.assertTrue({row["parameters"]["lightness"] for row in log} >= {-10,10})

    def test_adapt_failing_zone(self):
        rgb = np.full((128,3),110,np.uint8)
        source = (rgb,np.full(128,255,np.uint8))
        strong = dict(ZERO,lightness=4,shadows=4,highlights=4)
        result,log = cli.adapt("face_skin",source,strong)
        self.assertIn("skin_drift",log[0]["guards"])
        self.assertFalse(log[-1]["guards"])
        self.assertNotEqual(result,strong)
        validate_params({"face_skin":result})
        self.assertEqual(cli.adapt("face_skin",source,result)[0],result)

    def test_frozen_replay_and_integrity(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            original = root/"input.png"
            Image.fromarray(self.img).save(original)
            dest=root/"first"
            profile = dict(schema=cli.SCHEMA,engine=cli.VERSION,regions=self.params)
            cli.write_json(root/"profile.json",profile)
            args = SimpleNamespace(command="apply",input=original,out=dest,full=True,
                                   profile=root/"profile.json",edits=None,gpu="FAKE")
            with patch.object(cli,"segment",return_value=(self.maps,{"face_guard":"landmarks"})):
                self.assertTrue(cli.main(args)["full_written"])
            self.assertEqual(len(cli.read(dest/"retouch.ipynb")["cells"]),8)
            args.command="replay"
            args.recipe=dest/"recipe.json"
            args.out=root/"again"
            with patch.object(cli,"segment",side_effect=AssertionError("unexpected GPU")):
                cli.main(args)
            with Image.open(dest/"retouched.png") as a, Image.open(args.out/"retouched.png") as b:
                np.testing.assert_array_equal(np.asarray(a),np.asarray(b))
            with self.assertRaisesRegex(ValueError,"already exists"):
                cli.main(args)
            args.out=root/"bad"
            (dest/"weight.png").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError,"checksum"):
                cli.main(args)
            self.assertFalse(args.out.exists())
            Image.fromarray(self.img[10:]).save(original)
            with self.assertRaisesRegex(ValueError,"input mismatch"):
                cli.main(args)
