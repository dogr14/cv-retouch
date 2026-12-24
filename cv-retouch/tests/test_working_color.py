"""M4.5 working gamut, calibrated edits and delivery. Generated fixtures only."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import imagecodecs
import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src/scripts"))
import export_image as export
import local_grade
import precision_io as precision
import raw_develop as raw
import retouch
import retouch_core
import source_io as src
import studio
import working_color as work
from test_media_io import dng


class WorkingColor(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"source.png"
        self.p3=work.profile("Display P3")
        self.a=np.zeros((64,64,4),np.uint16)
        self.a[:,:,0]=np.arange(4096,dtype=np.uint16).reshape(64,64)+61440
        self.a[:,:,3]=65535
        self.spec=json.loads((retouch.CONFIG/"export_p3_tiff.json").read_bytes())

    def recipe(self):
        recipe=json.loads(retouch.DEFAULT.read_bytes())
        recipe["source"]=src.metadata(self.path)[0]
        path=self.root/"recipe.json"
        path.write_text(json.dumps(recipe))
        return path

    def test_saturated_ramp_preserves_4096_values_and_srgb_proxy(self):
        precision.png(self.path,self.a,self.p3)
        clipped=src.load(self.path,False,True)
        self.assertEqual(np.unique(clipped[:,:,0]).tolist(),[65535])
        job=SimpleNamespace(input=self.path,recipe=self.recipe(),command="export",
                            out=self.root/"wide",export_spec=retouch.CONFIG/"export_p3_tiff.json")
        retouch.main(job)
        out=job.out
        master,icc=precision.read_master(out,with_icc=True)
        self.assertEqual(icc,self.p3)
        np.testing.assert_array_equal(master,self.a)
        np.testing.assert_array_equal(src.tiff_samples(out/"export.tif"),self.a)
        with Image.open(out/"retouched.png") as preview:
            self.assertEqual(work.identify(preview.info["icc_profile"]),"sRGB")
            np.testing.assert_array_equal(np.asarray(preview),src.eight(clipped))
        report=json.loads((out/"export.json").read_bytes())
        self.assertEqual(report["working_profile"],"Display P3")
        self.assertEqual(report["working_icc_sha256"],hashlib.sha256(icc).hexdigest())
        self.assertEqual(report["gamut"],dict(samples=4096,threshold=257,srgb_changed=4096,output_changed=0))
        job.recipe=out/"recipe.json"
        job.export_spec=None
        job.out=self.root/"replay"
        retouch.main(job)
        np.testing.assert_array_equal(precision.read_master(job.out),self.a)

    def test_delivery_to_srgb_and_transparency(self):
        self.a[0,:,3]=0
        self.a[1,:,3]=1
        precision.png(self.path,self.a,self.p3)
        precision.write_master(self.root,self.a,self.p3)
        self.spec["color"]["profile"]="sRGB"
        result=export.publish(self.root,self.path,self.spec)
        self.assertEqual(result["gamut"]["samples"],4032)
        self.assertEqual(result["gamut"]["output_changed"],4032)
        self.assertTrue(any("ICC" in line for line in result["warnings"]))
        im=src.tiff_samples(self.root/"export.tif")
        np.testing.assert_array_equal(im,src.srgb16(self.a,"Display P3"))
        np.testing.assert_array_equal(im[:,:,3],self.a[:,:,3])
        np.testing.assert_array_equal(precision.read_master(self.root),self.a)

    def test_native_sources_and_conversion_between_wide_spaces(self):
        for name in work.BUILTINS:
            with self.subTest(name=name):
                path=self.root/(name+".png")
                precision.png(path,self.a,work.profile(name))
                np.testing.assert_array_equal(src.load(path,False,True,working_profile=name),self.a)
                other="Rec. 2020" if name!="Rec. 2020" else "Display P3"
                out=src.load(path,False,True,working_profile=other)
                expected=src.convert16(self.a,work.profile(name),work.profile(other))
                np.testing.assert_array_equal(out,expected)
                np.testing.assert_array_equal(out[:,:,3],self.a[:,:,3])
        a=src.eight(self.a)
        Image.fromarray(a).save(self.path,icc_profile=self.p3)
        np.testing.assert_array_equal(src.load(self.path,False,True,working_profile="Display P3"),
                                      a.astype(np.uint16)*257)
        plain=self.root/"plain.png"
        Image.fromarray(a).save(plain)
        np.testing.assert_array_equal(src.load(plain,False,True,working_profile="Display P3"),
                                      src.convert16(a.astype(np.uint16)*257,work.profile("sRGB"),self.p3))

    def test_legacy_portrait_delta_keeps_protection_and_residual(self):
        self.a[0,:,3]=65534
        self.a[3:7,:,:3]=[49000,32000,27000]
        before=src.srgb16(self.a,"Display P3")
        after=before.copy()
        after[4:6,:,:3]+=300
        after[20:21,:,1]=5000
        projected=src.convert16(after,work.profile("sRGB"),self.p3)
        baseline=src.convert16(before,work.profile("sRGB"),self.p3)
        expected=(self.a.astype(np.int32)+projected-baseline).clip(0,65535)
        src.apply_srgb_change(self.a,before,after,"Display P3")
        np.testing.assert_array_equal(after,expected)
        np.testing.assert_array_equal(after[:4],self.a[:4])
        np.testing.assert_array_equal(after[:,:,3],self.a[:,:,3])
        self.assertGreater(np.unique(after[20,:,0]).size,50)

    def test_linear_luminance_and_local_working_space(self):
        import color_ops
        config=json.loads(retouch.DEFAULT.read_bytes())["color"]
        config["saturation"]=-100
        grid=np.full((1024,1024),255,np.uint8)
        grid[:,:512]=0
        for name,weight in (("Display P3",.22897456),("Adobe RGB (1998)",.29734498),("Rec. 2020",.2627)):
            with self.subTest(name=name):
                a=self.a.copy()
                retouch_core.grade(a,config,name)
                encoded={"Display P3":1.055*weight**(1/2.4)-.055,
                         "Adobe RGB (1998)":weight**(256/563),
                         "Rec. 2020":1.099*weight**.45-.099}[name]
                np.testing.assert_allclose(a[-1,-1,:3],encoded*65535,atol=1)
                a=self.a.copy()
                a[0,:,3]=65534
                local_grade.apply(a,grid,dict(exposure=-50,saturation=0,warmth=0),working_profile=name)
                np.testing.assert_array_equal(a[1:,:32],self.a[1:,:32])
                np.testing.assert_array_equal(a[0,:,:3],self.a[0,:,:3])
                self.assertGreater(np.unique(a[1:,32:,0]).size,1500)
                steps=color_ops.validate(dict(color=color_ops.VERSION,steps=[dict(op="curves",
                    points=[[0,0],[255,128]],luma=dict(low=round(weight*255)-1,high=round(weight*255)+1))]))
                b=color_ops.transform(self.a[-1,-1:,:3],steps,name)
                self.assertAlmostEqual(float(b[0,0]),128*257,delta=1)

    def test_studio_wide_replay_and_override(self):
        precision.png(self.path,self.a,self.p3)
        spec=self.root/"out.json"
        self.spec["color"].update(working_profile="Rec. 2020",profile="Rec. 2020")
        spec.write_text(json.dumps(self.spec))
        job=SimpleNamespace(input=self.path,recipe=self.recipe(),stage="full",settings=None,
                            preset="neutral",out=self.root/"studio",export_spec=spec)
        studio.main(job)
        wide=precision.read_master(job.out)
        np.testing.assert_array_equal(wide,src.convert16(self.a,self.p3,work.profile("Rec. 2020")))
        job.recipe=job.out/"recipe.json"
        job.out=self.root/"replay"
        job.export_spec=None
        studio.main(job)
        np.testing.assert_array_equal(precision.read_master(job.out),wide)
        job.export_spec=retouch.CONFIG/"export_p3_tiff.json"
        job.out=self.root/"override"
        studio.main(job)
        np.testing.assert_array_equal(precision.read_master(job.out),self.a)

    def test_native_raw_does_not_reuse_or_replace_srgb_cache(self):
        path=self.root/"samples.dng"
        a=np.empty((192,256),np.uint16)
        a[0::2,0::2]=49000
        a[1::2,1::2]=8000
        a[0::2,1::2]=a[1::2,0::2]=12000
        dng(path,a)
        with patch.object(raw,"ROOT",self.root/"cache"):
            recipe=raw.recipe(path,src.sha(path))
            standard=src.load(path,False,True)
            cache=next(raw.ROOT.rglob("*.tif"))
            digest=src.sha(cache)
            for name in work.BUILTINS:
                wide=src.load(path,False,True,working_profile=name)
                direct=raw.render(raw.decode(path,recipe,working_profile=name),recipe,working_profile=name)
                np.testing.assert_array_equal(wide,direct)
                self.assertFalse(np.array_equal(wide,standard))
            self.assertEqual(list(raw.ROOT.rglob("*.tif")),[cache])
            self.assertEqual(src.sha(cache),digest)
            np.testing.assert_array_equal(src.load(path,False,True),standard)

    def test_reject_invalid_options_and_mislabeled_master(self):
        self.assertEqual(set(export.registry()["working_profiles"]),set(work.WEIGHTS))
        for name in ("original","unknown.icc",[],False,None):
            with self.assertRaises(ValueError):
                export.validate(dict(version=1,format="png",bit_depth=16,color=dict(working_profile=name)))
        with self.assertRaises(ValueError):
            export.validate(dict(version=1,format="png",bit_depth=8,color=dict(working_profile="Display P3")))
        with self.assertRaises(ValueError):
            src.load(self.path,working_profile="Display P3")
        precision.png(self.path,self.a,self.p3)
        precision.write_master(self.root,self.a,work.profile("sRGB"))
        with self.assertRaisesRegex(ValueError,"工作色域"):
            export.publish(self.root,self.path,self.spec)
        self.assertFalse((self.root/"export.tif").exists())
        self.assertFalse((self.root/"export.json").exists())
        with self.assertRaises(ValueError):
            work.identify(imagecodecs.cms_profile("linearrgb"))
        with self.assertRaises(ValueError):
            work.recipe_space(dict(working_profile="Display P3"))

    def test_cross_session_icc_and_10bit_output(self):
        # Same matrix / curves, generated in a different session.
        header=bytearray(self.p3)
        header[25]^=1
        self.assertEqual(work.identify(bytes(header)),"Display P3")
        precision.png(self.path,self.a,self.p3)
        precision.write_master(self.root,self.a,bytes(header))
        spec=dict(version=1,format="avif",bit_depth=10,color=dict(profile="Display P3"),
                  options=dict(lossless=True))
        result=export.publish(self.root,self.path,spec)
        self.assertEqual(result["working_profile"],"Display P3")
        out=imagecodecs.avif_decode((self.root/"export.avif").read_bytes())
        expected=np.rint(self.a[:,:,:3].astype(float)*1023/65535)
        np.testing.assert_array_equal(out[:,:,:3],expected)


if __name__=="__main__":
    unittest.main()
