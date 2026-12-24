"""Synthetic, CPU-only M1.3 regression tests."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import style_m13 as cli
from pearl_core import DEFAULT, BODY, FACE, geometry, local_maps, np, render, validate


class PearlTests(TestCase):
    def setUp(self):
        self.img=np.full((360,420,4),[218,172,155,255],np.uint8)
        self.img[:20,:,3]=80
        self.img[100:120,:,:3]=[230,21,23]
        self.ids=np.full((1024,1024),BODY,np.uint8)
        self.ids[:520]=FACE
        self.ids[:,900:]=4
        self.w=np.full_like(self.ids,255)
        self.pts=np.tile([.5,.4],(68,1))
        self.pts[[0,16,36,39,42,45]]=[[.2,.4],[.8,.4],[.3,.35],[.42,.35],[.58,.35],[.7,.35]]

    def test_geometry(self):
        self.assertEqual(geometry(self.pts,.8,self.ids),"detail")
        self.pts[30,0]=.34
        self.assertEqual(geometry(self.pts,.8,self.ids),"broad")
        self.assertEqual(geometry(self.pts,.05,self.ids),"locked")
        self.pts[30,1]=.84
        self.assertEqual(geometry(self.pts,.8,self.ids),"locked")

    def test_controls(self):
        for values in (dict(DEFAULT,body=101),dict(DEFAULT,smooth=True),dict(DEFAULT,foo=0),{}):
            with self.assertRaises(ValueError):
                validate(values)
        maps=local_maps(self.ids,self.w,self.pts,"detail")
        result,delta=render(self.img,maps,self.pts,"detail",dict.fromkeys(DEFAULT,0))
        np.testing.assert_array_equal(self.img,result)
        self.assertFalse(delta.any())

    def test_protection(self):
        maps=local_maps(self.ids,self.w,self.pts,"detail")
        result,d=render(self.img,maps,self.pts,"detail",DEFAULT)
        stats=cli.check_pixels(self.img,result,maps,d)
        self.assertGreater(min(stats.values()),0)
        self.assertFalse(d[:20].any())
        self.assertFalse(d[100:120].any())
        self.assertFalse(d[:,380:].any())
        self.assertFalse(d[144,210])
        self.assertFalse(d[126,150])
        self.assertTrue(d[245,140])
        result[0,0,3]=0
        with self.assertRaisesRegex(ValueError,"alpha"):
            cli.check_pixels(self.img,result,maps,d)

    def test_locked_body_only(self):
        maps=local_maps(self.ids,self.w,[],"locked")
        _,d=render(self.img,maps,[],"locked",DEFAULT)
        self.assertFalse(d[:180].any())
        self.assertTrue(d[240:].any())
        _,d=render(self.img,maps,[],"locked",dict(DEFAULT,body=0))
        self.assertFalse(d.any())

    def test_stage_transfer(self):
        import style_m14 as detail
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"in.png"
            Image.fromarray(self.img).save(path)
            maps=local_maps(self.ids,self.w,self.pts,"detail")
            opt=SimpleNamespace(input=path,out=root/"base",command="apply",full=True,
                                profile=None,gpu="mock",edits=None,_handoff={})
            with patch.object(cli,"infer",return_value=(maps,self.pts.tolist(),"detail",{})):
                self.assertTrue(cli.main(opt)["full_written"])
            opt.base=opt.out/"recipe.json"
            opt.out=root/"shared"
            opt.adapt=True
            with patch.object(detail.base,"render",side_effect=AssertionError("duplicate render")):
                self.assertTrue(detail.main(opt)["full_written"])
            self.assertFalse(hasattr(opt,"_handoff"))
            opt.out=root/"independent"
            self.assertTrue(detail.main(opt)["full_written"])
            np.testing.assert_array_equal(cli.load(root/"shared/retouched.png",False),
                                          cli.load(opt.out/"retouched.png",False))

    def test_clipping_counts(self):
        rng=np.random.default_rng(102)
        for c in (3,4):
            img=rng.integers(0,256,(513,41,c),dtype=np.uint8)
            rgb=img[:,:,:3] if c==3 else img[img[:,:,3]>0,:3]
            self.assertEqual(cli.checks(img),dict(black=np.any(rgb==0,axis=-1).mean(),
                                                 white=np.any(rgb==255,axis=-1).mean()))

    def test_apply_replay_and_retune(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"in.png"
            Image.fromarray(self.img).save(path)
            maps=local_maps(self.ids,self.w,self.pts,"detail")
            edit=root/"edits.json"
            cli.write_json(edit,{"rose":10})
            opt=SimpleNamespace(input=path,out=root/"first",command="apply",full=True,
                                profile=None,gpu="mock",edits=edit)
            with patch.object(cli,"infer",return_value=(maps,self.pts.tolist(),"detail",{})):
                self.assertTrue(cli.main(opt)["full_written"])
            self.assertEqual(len(cli.read(opt.out/"retouch.ipynb")["cells"]),8)
            opt.recipe=opt.out/"recipe.json"
            opt.command,opt.out,opt.edits="replay",root/"again",None
            with patch.object(cli,"infer",side_effect=AssertionError("unexpected inference")):
                self.assertTrue(cli.main(opt)["full_written"])
                np.testing.assert_array_equal(cli.load(root/"first/retouched.png",False),
                                              cli.load(opt.out/"retouched.png",False))
                cli.write_json(edit,{"body":0})
                opt.command,opt.out,opt.edits="retune",root/"retuned",edit
                self.assertEqual(cli.main(opt)["pixels"]["body"],0)
            opt.out=root/"bad"
            data=cli.read(opt.recipe)
            data["mode"]="locked"
            cli.write_json(opt.recipe,data)
            with self.assertRaisesRegex(ValueError,"digest"):
                cli.main(opt)
            self.assertFalse(opt.out.exists())
