"""M5.2 curve editing, soft masks and read-only replay without model files."""
import base64
from copy import deepcopy
from io import BytesIO
import json
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import test_agent_color
import test_jaw_shadow
import agent_jaw
import jaw_auto
import jaw_edit
from region_grade import grid_indices


class JawEditTests(unittest.TestCase):
    def setUp(self):
        self.f=test_jaw_shadow.ShadowTests()
        self.f.setUp()
        self.binding=dict(project="default",id="b"*24,revision=0,recipe="c"*64,side="right",
                          width=-2,parser="frozen",selection=None,protection="")
        self.base=jaw_edit.draft(self.f.frame,self.f.ctx,self.binding)

    def test_neutral_reproduces_automatic_on_both_sides(self):
        f=self.f
        old=f.frame.copy()
        oval=deepcopy(f.ctx["mesh"]["oval"])
        for side in ("left","right"):
            base=jaw_edit.draft(f.frame,f.ctx,dict(self.binding,side=side))
            ctx,influence=jaw_edit.apply(f.ctx,base,json.loads(json.dumps(base)))
            auto,grid,_=jaw_auto.preview(f.frame,f.labels,f.ctx,side)
            after,used,_=jaw_auto.preview(f.frame,f.labels,ctx,side,influence=influence)
            np.testing.assert_array_equal(auto,after)
            np.testing.assert_array_equal(grid,used)
            motion=influence.image(base["crop"])
            l,t,r,b=base["crop"]
            self.assertEqual((motion.shape,motion.max()),((b-t,r-l),255))
            self.assertGreater(np.count_nonzero(motion),0)
        np.testing.assert_array_equal(old,f.frame)
        self.assertEqual(f.ctx["mesh"]["oval"],oval)

    def test_weights_multiply_before_sampling_and_zero_stops(self):
        f=self.f
        def peak(weight,paint=None):
            ctx,inf=jaw_edit.apply(f.ctx,self.base,dict(self.base,weights=[weight]*5),paint)
            _,_,stats=jaw_auto.preview(f.frame,f.labels,ctx,"right",influence=inf)
            self.assertEqual(stats["geometry"]["fine_edges_changed"],0)
            return stats["geometry"]["max_motion_px"]
        full=peak(1)
        self.assertAlmostEqual(peak(.5),full*.5,places=3)
        self.assertAlmostEqual(peak(.75,np.full((1024,1024),192,np.uint8)),full*.75*192/255,places=3)
        with self.assertRaises(ValueError):
            peak(0)

    def test_knots_and_crop_use_global_pixel_centres(self):
        paint=np.tile(np.arange(1024,dtype=np.uint8),(1024,1))
        paint[:180]=0
        influence=jaw_edit.Influence(np.array([10,20]),np.array([1,0]),np.arange(5)*10,
                                     np.array([1,0,1,1,.5]),paint,(300,200))
        gain=np.ones((50,60),np.float32)
        influence.attenuate(gain,(5,10,65,60))
        self.assertTrue((gain[0]==0).all())
        line=gain[-1]
        for x,scale in ((5,1),(10,1),(15,.5),(20,0),(25,.5),(30,1),(50,.5),(63,.5)):
            self.assertAlmostEqual(line[x-5],scale*int(paint[-1,grid_indices(300)[x]])/255,places=6)

    def test_offset_only_moves_the_selected_seed_along_its_normal(self):
        f=self.f
        edit=dict(self.base,offset_px=[0,0,2,0,0])
        ctx,_=jaw_edit.apply(f.ctx,self.base,edit)
        delta=np.array(ctx["mesh"]["oval"])-np.array(f.ctx["mesh"]["oval"])
        self.assertEqual(np.flatnonzero(np.any(delta!=0,axis=1)).tolist(),[7])
        np.testing.assert_allclose(delta[7],2*np.array(self.base["normals"][2]))

    def test_rejects_changed_metadata_pixels_and_invalid_vectors(self):
        f=self.f
        for field,value in (("revision",1),("side","left"),("project","a"*32),("recipe","a"*64),
                            ("protection","d"*64),("selection","e"*64),("weight_map","f"*64),
                            ("parser","zoom6"),("id","d"*24)):
            current=jaw_edit.draft(f.frame,f.ctx,{**self.binding,field:value})
            self.assertNotEqual(current["base"],self.base["base"])
            with self.assertRaises(ValueError):
                jaw_edit.apply(f.ctx,current,self.base)
        modified=f.frame.copy()
        modified[0,0,0]^=1
        with self.assertRaises(ValueError):
            jaw_edit.apply(f.ctx,jaw_edit.draft(modified,f.ctx,self.binding),self.base)
        for kw in (dict(weights=[0]*6),dict(weights=[True]*5),dict(weights=[1.1]*5),
                   dict(weights=[float("nan")]*5),dict(offset_px=[-1e10]*5),
                   dict(normals=[[1,0]]*5),dict(points=[]),dict(crop=[1]*4),dict(extra=True)):
            with self.assertRaises(ValueError):
                jaw_edit.apply(f.ctx,self.base,dict(self.base,**kw))
        with self.assertRaises(ValueError):
            jaw_edit.apply(f.ctx,self.base,self.base,np.ones((512,512),np.uint8))

    def test_saved_paint_replay_reads_only_bound_selection_and_current_protection(self):
        f=self.f
        fx=test_agent_color.AgentTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.addCleanup(fx.d.timeline.close)
        params=fx.call("open")["params"]
        def save(paint):
            return fx.d.save_selection(dict(id=fx.key,name="soft",params=params,
                                         weights=base64.b64encode(paint).decode()))["selection"]
        paint=np.full((1024,1024),128,np.uint8)
        paint[:80]=0
        soft=save(paint)
        other=save(np.full_like(paint,255))
        req=dict(id=fx.key,revision=0,side="right")
        def call(**kwargs):
            return agent_jaw.request(fx.d,kwargs)
        with patch("style_m14.metadata",return_value=({},{})), \
             patch("style_m14.frozen",return_value=(f.ctx,(f.labels,None))), \
             patch("face_guard.for_step",return_value=f.ctx), \
             patch("color_agent.compose",return_value=f.frame):
            auto=call(**req)
            draft=call(**req,draft=True,weight_map=soft)
            self.assertEqual(draft["state"],"draft")
            curve=draft["curve"]
            self.assertEqual(curve["binding"]["weight_map"],soft)
            self.assertEqual(set(draft["files"]),{"before"})
            web=call(**req,curve=curve,weight_map=soft)
            replay=call(id=fx.key,curve=curve)
            self.assertEqual(web["state"],"review")
            self.assertEqual(web["files"],replay["files"])
            self.assertAlmostEqual(web["report"]["geometry"]["max_motion_px"],
                                   auto["report"]["geometry"]["max_motion_px"]*128/255,places=3)
            with Image.open(BytesIO(base64.b64decode(web["files"]["motion"]))) as image:
                self.assertEqual(image.getextrema(),(0,255))
            self.assertEqual(call(id=fx.key,curve=dict(curve,weights=[0]*5))["state"],"unchanged")
            for kw in (dict(side="left"),dict(weight_map=other),dict(selection=other),
                       dict(revision=1),dict(width=-1.75)):
                with self.assertRaises(ValueError):
                    call(id=fx.key,curve=curve,**kw)
            self.assertEqual(fx.d.pipeline(fx.key).read()["revision"],0)
            self.assertEqual(len(fx.d.selections(fx.key)),2)
            bits=base64.b64encode(np.packbits(np.ones_like(paint))).decode()
            mask=fx.d.save_mask(dict(id=fx.key,bits=bits))["mask"]
            fx.d.process_steps(dict(id=fx.key,revision=0,action="protect",mask=mask))
            with self.assertRaises(ValueError):
                call(id=fx.key,curve=curve)
            protected=call(**dict(req,revision=1),weight_map=soft)
            self.assertEqual(protected["state"],"unchanged")
            self.assertNotIn("files",protected)
