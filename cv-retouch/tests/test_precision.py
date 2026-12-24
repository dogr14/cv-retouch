"""M4.4 tests. Compare samples, not just file headers or display previews."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

import imagecodecs
import numpy as np
from PIL import Image, PngImagePlugin

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src/scripts"))
import source_io as src
import precision_io as precision
import export_image as export
import retouch
import studio
import local_grade
import pearl_core
import pearl_detail
import style_m13
from test_media_io import dng


class Precision(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"原图.png"
        self.a=np.random.default_rng(9).integers(0,65536,(68,137,4),np.uint16)
        self.icc=src.SRGB.tobytes()
        self.spec=self.root/"spec.json"

    def test_native_formats(self):
        png=PngImagePlugin.PngInfo()
        xmp=b"<x:xmpmeta>hello</x:xmpmeta>"
        png.add_itxt("XML:com.adobe.xmp",xmp.decode())
        ex=Image.Exif()
        ex[271]="Test"
        ex[34665]={34855:100,42033:"private"}
        Image.new("RGB",(137,68)).save(self.path,pnginfo=png,exif=ex)
        for i,(fmt,bits,opts) in enumerate([
                ("png",16,{}),("psd",16,{}),("tiff",16,{}),("tiff",16,{"compression":"none"}),
                ("tiff",16,{"compression":"deflate"}),("avif",10,{}),
                ("avif",10,{"lossless":True}),("avif",8,{"lossless":True})]):
            with self.subTest(fmt=fmt,bits=bits,opts=opts):
                q=self.root/str(i)
                q.mkdir()
                Image.fromarray(src.eight(self.a)).save(q/"retouched.png")
                if bits>8:
                    precision.write_master(q,self.a,self.icc)
                report=export.publish(q,self.path,dict(version=1,format=fmt,bit_depth=bits,
                                      options=opts,metadata=dict(xmp=True,dpi=300)))
                target=q/report["spec"]["filename"]
                info=src.probe(target)
                self.assertEqual(info["bit_depth"],bits)
                self.assertEqual(report["bit_depth"],bits)
                self.assertIn(report["master"],report["sha256"])
                self.assertEqual(src.load(target,False,True).shape,self.a.shape)
                if fmt=="avif":
                    b=imagecodecs.avif_decode(target.read_bytes())
                    expected=src.eight(self.a) if bits==8 else np.rint(self.a.astype(float)*1023/65535).astype(np.uint16)
                    np.testing.assert_array_equal(b[...,3],expected[...,3])
                    if opts.get("lossless"):
                        np.testing.assert_array_equal(b,expected)
                else:
                    np.testing.assert_array_equal(src.load(target,False,True),self.a)
                    self.assertEqual(info["camera"]["ISOSpeedRatings"],"100")
                    self.assertEqual(info["camera"]["Make"],"Test")
                    self.assertNotIn(42033,src.extras(target)[1].get_ifd(34665))
                    self.assertEqual(src.extras(target)[0]["xmp"],xmp)
                    self.assertAlmostEqual(info["dpi"][0],300,delta=1)

    def test_refuse_fake_master_and_invalid_depth(self):
        for fmt,bits in [("jpeg",16),("webp",16),("avif",16),("tiff",10),("png",True)]:
            with self.assertRaises(ValueError):
                export.validate(dict(version=1,format=fmt,bit_depth=bits))
        Image.new("RGB",(20,20)).save(self.path)
        with self.assertRaisesRegex(ValueError,"母版"):
            export.publish(self.root,self.path,dict(version=1,format="png",bit_depth=16))
        Image.new("RGB",(20,20)).save(self.root/precision.MASTER)
        with self.assertRaisesRegex(ValueError,"8 位"):
            export.publish(self.root,self.path,dict(version=1,format="png",bit_depth=16))


    def fixture(self):
        # Adjacent pixels with identical 8-bit previews but different native codes.
        ramp=np.arange(4096,dtype=np.uint16).reshape(64,64)+27000
        a=np.dstack([ramp+9000,ramp,ramp-2000])
        precision.png(self.path,a,self.icc)
        recipe=json.loads(retouch.DEFAULT.read_bytes())
        recipe["source"]=src.metadata(self.path)[0]
        recipe["color"]["ev"]=.12
        path=self.root/"base.json"
        path.write_text(json.dumps(recipe))
        self.spec.write_text(json.dumps(dict(version=1,format="png",bit_depth=16)))
        return a,path

    def test_cli_real_levels_and_recipe_replay(self):
        a,path=self.fixture()
        job=SimpleNamespace(input=self.path,recipe=path,command="export",
                            out=self.root/"retouch",export_spec=self.spec)
        retouch.main(job)
        out=precision.read_master(job.out)
        self.assertGreater(len(np.unique(out[:,:,0])),3900)
        linear=((a.astype(float)/65535+.055)/1.055)**2.4*2**.12
        expected=np.rint((1.055*linear**(1/2.4)-.055)*65535)
        np.testing.assert_allclose(out,expected,atol=1)
        np.testing.assert_array_equal(out,src.load(job.out/"export.png",False,True))
        job.recipe=job.out/"recipe.json"
        job.out=self.root/"replay"
        job.export_spec=None
        retouch.main(job)
        np.testing.assert_array_equal(out,precision.read_master(job.out))

    def test_studio_tone_and_replay(self):
        _,path=self.fixture()
        job=SimpleNamespace(input=self.path,recipe=path,stage="full",settings=None,
                            preset="clear",out=self.root/"studio",export_spec=self.spec)
        studio.main(job)
        out=precision.read_master(job.out)
        self.assertGreater(len(np.unique(out[:,:,0])),3500)
        job.recipe=job.out/"recipe.json"
        job.out=self.root/"studio_replay"
        job.export_spec=None
        studio.main(job)
        np.testing.assert_array_equal(out,precision.read_master(job.out))

    def test_local_stack_preserves_alpha_and_protection(self):
        import color_ops
        from portrait import frequency_patch
        from retouch_core import smooth, sample, cv2
        a=self.a.copy()
        a[:,:,3]=65535
        a[0:2,:,3]=65534
        mask=np.full((1024,1024),255,np.uint8)
        mask[:,:512]=0
        params=[
            dict(exposure=5,warmth=0,saturation=0,smooth=45,sculpt=35),
            dict(tool="blur",blend="normal",opacity=30,feather=4,strength=50),
            dict(color=color_ops.VERSION,steps=[dict(op="curves",points=[[0,0],[128,140],[255,255]],
                                                     luma=dict(low=60,high=200,feather=10))])]
        for p in params:
            before=a.copy()
            self.assertGreater(local_grade.apply(a,mask,p,mask),0)
            np.testing.assert_array_equal(a[:2],before[:2])
            np.testing.assert_array_equal(a[:,:65],before[:,:65])
            np.testing.assert_array_equal(a[:,:,3],before[:,:,3])
            changed=a[:,:,0]!=before[:,:,0]
            self.assertGreater(np.unique(a[:,:,0][changed]).size,300)
        before=a.copy()
        frequency_patch(a,np.ones(a.shape[:2],np.float32),.5,.2,.4)
        smooth(a,np.full(a.shape[:2],255,np.uint8),dict(radius=.005,feather=.01,texture=.7,strength=.5))
        np.testing.assert_array_equal(a[:2],before[:2])
        self.assertGreater(np.unique(a[:,:,1]).size,1000)
        y,x=np.indices(a.shape[:2],np.float32)
        out=sample(a,x+.25,y,cv2.INTER_LINEAR)
        self.assertEqual(out.dtype,np.uint16)
        np.testing.assert_array_equal(out[:,:,3],a[:,:,3])
        self.assertGreater(np.unique(out[:,:,0]).size,1000)

    def test_pearl_and_detail(self):
        a,_=self.fixture()
        a=np.dstack((a,np.full(a.shape[:2],65535,np.uint16)))
        a[0,:,3]=65534
        grid=np.full((1024,1024),pearl_core.BODY,np.uint8)
        weight=np.full_like(grid,240)
        weight[:,:256]=0
        out,diff=pearl_core.render(a,(grid,weight),[],"locked",pearl_core.DEFAULT)
        stats=style_m13.check_pixels(a,out,(grid,weight),diff)
        self.assertGreater(stats["body"],0)
        np.testing.assert_array_equal(out[0],a[0])
        np.testing.assert_array_equal(out[:,:16],a[:,:16])
        self.assertEqual(diff.dtype,np.uint16)
        masks=np.full((*a.shape[:2],5),90,np.uint8)
        face=pearl_detail.mix(out[:,:,:3],masks,pearl_detail.DEFAULT)
        self.assertEqual(face.dtype,np.uint16)
        depth,blush,eye,glint,lip=[90*pearl_detail.DEFAULT[k]/25500 for k in pearl_detail.AXES]
        adjusted=out[:,:,:3].astype(float)/257-depth*15+blush*np.array([3,-9,1])
        shine=eye*.43+glint*.8+lip*.54
        expected=np.rint((adjusted*(1-shine)+np.array([255,247,255])*shine)*257)
        np.testing.assert_allclose(face,expected,rtol=0,atol=1)
        self.assertEqual(np.unique(pearl_detail.mix(a[:,:,:3],masks,pearl_detail.ZERO)[:,:,0]).size,4096)

    def test_profile_and_resize(self):
        a,_=self.fixture()
        for name in precision.BUILTINS:
            with self.subTest(profile=name):
                folder=self.root/name
                folder.mkdir()
                precision.write_master(folder,a,self.icc)
                report=export.publish(folder,self.path,dict(version=1,format="tiff",bit_depth=16,
                    color=dict(profile=name),resize=dict(mode="percent",percent=75)))
                self.assertEqual(report["dimensions"],(48,48))
                path=folder/"export.tif"
                self.assertEqual(src.extras(path)[0]["icc_profile"],precision.profile(name))
                self.assertGreater(np.unique(src.load(path,False,True)[:,:,1]).size,1000)
        # An invisible red border must not tint a blue subject during downsampling.
        a=np.zeros((64,64,4),np.uint16)
        a[:,:32,0]=65535
        a[:,32:,2:]=65535
        result=precision.resize(a,(20,20),"lanczos")
        self.assertFalse(result[:,:,0].any())
        self.assertTrue((result[:,:,2][result[:,:,3]>0]==65535).all())


    def test_layered_delivery(self):
        a,_=self.fixture()
        for fmt in ("psd","psb"):
            for bits in (8,16):
                with self.subTest(fmt=fmt,bits=bits):
                    folder=self.root/(fmt+str(bits))
                    folder.mkdir()
                    Image.fromarray(src.eight(~a)).save(folder/"retouched.png")
                    if bits==16:
                        precision.write_master(folder,~a,self.icc)
                    report=export.publish(folder,self.path,dict(version=1,format=fmt,bit_depth=bits,
                                          options=dict(layered=True)))
                    self.assertEqual(report["layers"],["Original","Retouched"])
                    path=folder/report["spec"]["filename"]
                    self.assertEqual(int.from_bytes(path.read_bytes()[4:6],"big"),2 if fmt=="psb" else 1)
                    expected=~a if bits==16 else src.eight(~a)
                    np.testing.assert_array_equal(src.load(path,False,bits==16),expected)

    def test_legacy_develop_and_controls(self):
        raw=src.raw
        d1=raw.defaults("a"*64,1)
        d2=raw.defaults("a"*64)
        for d in (d1,d2):
            raw.validate(d,"a"*64)
        self.assertNotIn("blacks",d1["tone"])
        rgb=self.a[:,:,:3].copy()
        before=raw.render(rgb,d1)
        np.testing.assert_array_equal(before,raw.render(rgb,d2))
        for name in ("blacks","whites","vibrance"):
            d=raw.defaults("a"*64)
            d["tone"][name]=25
            self.assertFalse(np.array_equal(before,raw.render(rgb,d)))
            d["tone"][name]=101
            with self.assertRaises(ValueError):
                raw.validate(d,"a"*64)
        d1["tone"]["blacks"]=1
        with self.assertRaises(ValueError):
            raw.validate(d1,"a"*64)

    def test_full_gradient_and_tagged_gray(self):
        gray=np.arange(65536,dtype=np.uint16).reshape(256,256)
        a=np.dstack([gray,gray,gray,~gray])
        precision.png(self.path,a,self.icc)
        np.testing.assert_array_equal(src.load(self.path,False,True),a)
        path=self.root/"gray.tif"
        precision.tiff(path,np.dstack([gray]*3),self.icc,"lzw",300,None,None,False)
        np.testing.assert_array_equal(src.load(path,False,True)[:,:,1],gray)
        raw_gray=self.root/"monochrome.png"
        precision.png(raw_gray,gray,imagecodecs.cms_profile("sgray"))
        result=src.load(raw_gray,False,True)
        self.assertEqual(result.shape,(256,256,3))
        np.testing.assert_allclose(result[:,:,1],gray,atol=2,rtol=0)


    def test_avif_opaque_alpha_and_odd_size(self):
        a=self.a[:61,:87].copy()
        a[:,:,3]=65535
        precision.png(self.path,a,self.icc)
        precision.write_master(self.root,a,self.icc)
        export.publish(self.root,self.path,dict(version=1,format="avif",bit_depth=10,options={"lossless":True}))
        result=imagecodecs.avif_decode((self.root/"export.avif").read_bytes())
        expected=np.rint(a[:,:,:3].astype(float)*1023/65535)
        np.testing.assert_array_equal(result[:,:,:3],expected)

