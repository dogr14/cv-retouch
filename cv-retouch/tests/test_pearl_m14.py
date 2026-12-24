"""CPU-only regression tests for M1.4."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import style_m14 as cli
from pearl_detail import (DEFAULT, ZERO, build, mix, np, paired, validate, search)
from pearl_core import local_maps, FACE, BODY
from region_grade import features


class DetailTests(TestCase):
    def setUp(self):
        self.img=np.full((400,400,4),[208,155,139,255],np.uint8)
        self.img[:70,:,3]=110
        self.img[218:238,150:250,:3]=[195,74,84]
        self.pts=np.tile([.50,.45],(68,1))
        self.pts[[0,16,36,39,42,45]]=[[.2,.4],[.8,.4],[.3,.35],[.42,.35],[.58,.35],[.7,.35]]
        self.pts[48:60]=[[.37,.55],[.42,.53],[.47,.52],[.5,.53],[.53,.52],[.58,.53],
                         [.63,.55],[.59,.58],[.55,.60],[.50,.61],[.45,.60],[.41,.58]]
        self.pts[60:68]=[[.4,.55],[.45,.54],[.5,.54],[.55,.54],[.6,.55],[.55,.56],[.50,.56],[.45,.56]]
        ids=np.full((1024,1024),FACE,np.uint8)
        ids[720:]=BODY
        self.maps=local_maps(ids,np.full_like(ids,255),self.pts,"detail")

    def test_alignment_and_alpha(self):
        rgb=np.random.default_rng(12).integers(10,230,(140,180,3),np.uint8)
        paired(rgb,rgb+6,local=True)
        with self.assertRaises(ValueError):
            paired(rgb,rgb[::-1])
        with self.assertRaises(ValueError):
            paired(rgb,rgb[:-1])
        shifted=np.full_like(self.img,255)
        with self.assertRaisesRegex(ValueError,"alpha"):
            paired(self.img,shifted)

    def test_identity_and_regions(self):
        (l,t,r,b),m=build(self.img,self.maps,self.pts)
        roi=self.img[t:b,l:r,:3]
        np.testing.assert_array_equal(mix(roi,m,ZERO),roi)
        self.assertTrue(m[:,:,4].any())
        self.assertFalse(m[220-t,200-l].any())
        self.assertFalse(m[140-t,144-l].any())
        self.assertFalse(m[285-t:].any())
        self.assertFalse(m[:70-t].any())
        lip=mix(roi,m,dict(ZERO,lip_gloss=95))
        np.testing.assert_array_equal(lip[m[:,:,4]==0],roi[m[:,:,4]==0])
        self.assertTrue(np.any(lip!=roi))
        for candidate in (dict(DEFAULT,blush=101),dict(DEFAULT,depth=True),dict(DEFAULT,bad=1)):
            with self.assertRaises(ValueError):
                validate(candidate)

    def test_search_beats_identity(self):
        rgb=self.img[:100,:100,:3].copy()
        masks=np.zeros((100,100,5),np.uint8)
        masks[:,:,0]=180
        goal=mix(rgb,masks,dict(ZERO,depth=42))
        sample=rgb[0]
        chosen,rows=search(rgb,goal,masks,(features(sample),sample,masks[0]))
        self.assertLess(chosen["loss"],rows[0]["loss"])
        self.assertFalse(chosen["guards"])
        self.assertEqual(chosen["parameters"]["lip_gloss"],0)

    def test_replay_and_corrupt_layer(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/"src.png"
            Image.fromarray(self.img).save(src)
            edits=root/"edits.json"
            cli.write_json(edits,dict(ZERO,lip_gloss=90))
            profile=root/"profile.json"
            cli.write_json(profile,dict(engine=cli.VERSION,parameters=DEFAULT,
                                        base=dict.fromkeys(cli.base.DEFAULT,0)))
            opt=SimpleNamespace(command="apply",input=src,out=root/"first",gpu="stub",base=None,
                                profile=profile,full=True,edits=edits,adapt=False)
            with patch.object(cli,"infer",return_value=(self.maps,self.pts.tolist(),"detail",{})):
                self.assertTrue(cli.main(opt)["full_written"])
            opt.command,opt.recipe,opt.out,opt.edits="replay",opt.out/"recipe.json",root/"again",None
            with patch.object(cli,"infer",side_effect=AssertionError("unexpected inference")):
                cli.main(opt)
            np.testing.assert_array_equal(cli.load(opt.out/"retouched.png",False),
                                          cli.load(root/"first/retouched.png",False))
            (root/"first/shimmer.png").write_bytes(b"corrupt")
            opt.out=root/"bad"
            with self.assertRaisesRegex(ValueError,"checksum"):
                cli.main(opt)
            self.assertFalse(opt.out.exists())

    def test_broad_skips_all_details(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/"src.png"
            Image.fromarray(self.img).save(src)
            opt=SimpleNamespace(command="apply",input=src,out=root/"job",gpu="stub",base=None,
                                profile=None,full=False,edits=None,adapt=False)
            self.pts[30,0]=.34
            with patch.object(cli,"infer",return_value=(self.maps,self.pts.tolist(),"broad",{})):
                result=cli.main(opt)
            self.assertEqual(result["detail_pixels"],0)
            self.assertFalse((opt.out/"lip_gloss.png").exists())
