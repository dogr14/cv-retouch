"""Directional geometry, plan templates and protected-pixel regressions."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
import changzhao  # noqa: F401 - Initialize legacy script imports.
import beauty_warp as bw
import agent_notebook as nb
import color_metrics
import portrait_pipeline as pipeline
import test_agent_color as fixture


class CatalogTests(unittest.TestCase):
    def test_catalog_is_read_only_and_closed(self):
        context=fixture.AgentTests()
        context.setUp()
        self.addCleanup(context.doCleanups)
        data=dict(action="build",id=context.key,revision=0)
        for name in nb.BEAUTY_TEMPLATES:
            book=nb.dispatch(context.d,dict(data,template=name))
            self.assertEqual([c["id"] for c in book["cells"]],["baseline","analysis","step-1","review"])
            self.assertEqual(json.loads(book["cells"][2]["source"])["step"]["op"],"beauty")
        for name in ("../../private","missing","03_eyes.json",None):
            with self.assertRaises(ValueError):
                nb.dispatch(context.d,dict(data,template=name))
        context.d.local_frame.assert_not_called()
        self.assertFalse(context.d.timeline.get(context.key))


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.shape=(600,500)
        self.face=np.tile([250.,145.],(68,1))
        self.face[[0,2,5,8,11,14,16]]=[
            [170,125],[176,153],[193,180],[250,214],[307,180],[324,153],[330,125]]
        self.face[[36,39,42,45,57]]=[[200,128],[230,128],[270,128],[300,128],[250,178]]
        self.face[[31,33,35,48,51,54]]=[[234,145],[250,149],[266,145],[222,170],[250,162],[278,170]]
        self.face/=np.array(self.shape[::-1])-1
        xy=np.zeros((133,2))
        xy[[5,6,7,8,11,12]]=[[355,273],[145,273],[392,416],[108,416],[337,517],[163,517]]
        self.pose=(xy,np.ones(133))

    def field(self,**adj):
        return bw.Field(self.shape,self.face,self.pose,adj)

    def image(self):
        return np.random.default_rng(13).integers(1,255,(*self.shape,3),dtype=np.uint8)

    def sample(self,field,x,y):
        xx=np.array([[x]],np.float32)
        yy=np.array([[y]],np.float32)
        field.displace(xx,yy,1)
        return float(xx[0,0]),float(yy[0,0])

    def test_eye_scale_keeps_both_centers(self):
        for center in (215,285):
            for amount in (5,-5):
                f=self.field(eye_size=amount)
                self.assertEqual(self.sample(f,center,128),(center,128))
                x,y=self.sample(f,center+6,128)
                self.assertAlmostEqual(x,center+6/(1+amount/100),places=4)
                self.assertEqual(y,128)
                self.assertEqual(self.sample(f,250,128),(250,128))

    def test_face_and_torso_inverse_maps(self):
        jaw=self.field(jaw_width=-3)
        self.assertLess(self.sample(jaw,193,180)[0],193)
        self.assertGreater(self.sample(jaw,307,180)[0],307)
        self.assertLess(self.sample(self.field(chin_length=2),250,214)[1],214)
        neck=self.field(neck_length=5)
        self.assertAlmostEqual(self.sample(neck,250,273)[1],273-(273-214)*.05,places=4)
        self.assertEqual(self.sample(neck,250,214),(250,214))
        self.assertEqual(self.sample(neck,250,420),(250,420))
        self.assertGreater(self.sample(self.field(waist_width=-4),282,422)[0],282)
        self.assertGreater(self.sample(self.field(shoulder_width=-2),355,273)[0],355)
        self.assertLess(self.sample(self.field(neck_width=-5),240,244)[0],240)

    def test_facial_anchors_and_directions(self):
        spacing=self.field(eye_spacing=-2)
        self.assertLess(self.sample(spacing,215,128)[0],215)
        self.assertGreater(self.sample(spacing,285,128)[0],285)
        corners=self.field(outer_canthus_lift=3)
        for x in (200,300):
            self.assertGreater(self.sample(corners,x,128)[1],128)
        for x in (215,230,270,285):
            self.assertEqual(self.sample(corners,x,128),(x,128))
        nose=self.field(nose_width=-3)
        self.assertLess(self.sample(nose,234,145)[0],234)
        self.assertGreater(self.sample(nose,266,145)[0],266)
        self.assertEqual(self.sample(nose,250,162),(250,162))
        lips=self.field(mouth_width=-2,lip_height=4)
        self.assertGreater(self.sample(lips,250,162)[1],162)
        self.assertLess(self.sample(lips,250,178)[1],178)
        self.assertLess(self.sample(lips,222,170)[0],222)
        self.assertEqual(self.sample(lips,250,149),(250,149))
        self.face[35]=self.face[31]
        with self.assertRaises(ValueError):
            self.field(nose_width=-2)

    def test_templates_and_protection(self):
        src=np.dstack((self.image(),np.full(self.shape,255,np.uint8)))
        src[115:130,210:223,3]=128
        grid=np.full((1024,1024),255,np.uint8)
        grid[:,:405]=0
        blocked=pipeline.native(src,grid)==0
        plans=sorted(p for p in (ROOT/"config"/"beauty").glob("*.json") if "_contour_" not in p.name)
        self.assertEqual(len(plans),14)
        for path in plans:
            with self.subTest(plan=path.name):
                plan=json.loads(path.read_text(encoding="utf-8-sig"))
                pipeline.validate(plan)
                out=src.copy()
                step=plan["steps"][0]
                pipeline.apply_step(out,grid,None,self.face,step,pose=self.pose)
                np.testing.assert_array_equal(out[blocked],src[blocked])
                np.testing.assert_array_equal(out[...,3],src[...,3])
                self.assertTrue((out!=src).any())

    def cutout(self):
        self.pose[0][[9,10]]=[[420,535],[80,535]]
        self.pose[1][91:]=0
        src=np.full((*self.shape,4),[0,255,0,0],np.uint8)
        # A solid color on an adversarial hidden green matte.
        src[222:550,180:321]=[209,60,48,255]
        src[222:550,[179,321]]=[209,60,48,160]
        src[255:355,121:380]=[209,60,48,255]
        return src

    def test_contour_grows_and_shrinks_without_halos(self):
        src=self.cutout()
        grid=np.full((1024,1024),255,np.uint8)
        grid[:,:480]=0
        for amount in (-6,6):
            out=src.copy()
            step=dict(op="beauty",adjust=dict(waist_width=amount),silhouette=True)
            support,_=pipeline.apply_step(out,grid,None,None,step,pose=self.pose)
            y=422
            edge=np.flatnonzero(out[y,:,3]>=128)[-1]
            self.assertGreater((edge-321)*amount,0)
            np.testing.assert_array_equal(out[:,:230],src[:,:230])
            np.testing.assert_array_equal(out[support==0],src[support==0])
            np.testing.assert_array_equal(out[out[...,3]==0,:3],src[out[...,3]==0,:3])
            self.assertTrue(np.all(out[out[...,3]>0,:3]==[209,60,48]))
            metrics=color_metrics.measure(src,out,grid,grid==0,grid,{},alpha_mask=support)
            self.assertTrue(metrics["passed"])
            self.assertGreater(metrics["contour"]["gained" if amount>0 else "lost"],0)
            self.assertEqual(metrics["contour"]["alpha_outside"],0)
            out[32,20,3]=128
            bad=color_metrics.measure(src,out,grid,grid==0,grid,{},alpha_mask=support)
            self.assertFalse(bad["checks"]["alpha"])
            self.assertEqual(bad["protected_changed"],1)
            self.assertEqual(bad["outside_changed"],1)

    def test_contour_templates_and_input_constraints(self):
        src=self.cutout()
        for i in (5,6):
            a,b=self.pose[0][[i,i+2]].astype(int)
            cv2.line(src,a,b,(209,60,48,255),52)
        grid=np.full((1024,1024),255,np.uint8)
        for path in sorted((ROOT/"config"/"beauty").glob("*_contour_*.json")):
            plan=json.loads(path.read_text(encoding="utf-8-sig"))
            pipeline.validate(plan)
            step=plan["steps"][0]
            self.assertTrue(step["silhouette"])
            out=src.copy()
            pipeline.apply_step(out,grid,None,self.face,step,pose=self.pose)
            self.assertTrue((out[...,3]!=src[...,3]).any(),path.name)
        step=dict(op="beauty",adjust=dict(waist_width=-5),silhouette=True)
        for invalid in [src[...,:3],np.full_like(src,255),np.zeros_like(src)]:
            with self.assertRaises(ValueError):
                pipeline.apply_step(invalid,grid,None,None,step,pose=self.pose)
        with self.assertRaises(ValueError):
            pipeline.apply_step(src.copy(),grid*0,None,None,step,pose=self.pose)
        for steps in [[step,dict(op="invert")],[dict(step,silhouette=1)],
                      [dict(step,adjust={"jaw_width":-2})],[dict(step,prevent_clipping=True)]]:
            with self.assertRaises(ValueError):
                pipeline.validate(dict(pipeline=pipeline.VERSION,scope={"whole":True},steps=steps))

    def test_contour_hand_and_forearm_lock(self):
        src=self.cutout()
        self.pose[0][9]=[305,430]
        self.pose[0][91:95]=[[160,405],[180,402],[190,445],[164,433]]
        self.pose[1][91:95]=.8
        out=src.copy()
        step=dict(op="beauty",silhouette=True,adjust={"waist_width":-6})
        grid=np.full((1024,1024),255,np.uint8)
        pipeline.apply_step(out,grid,None,None,step,pose=self.pose)
        np.testing.assert_array_equal(out[411:432,173:184],src[411:432,173:184])
        np.testing.assert_array_equal(out[420:440,312:330],src[420:440,312:330])
        self.assertTrue((out!=src).any())

    def test_explicit_edge_pushes_require_real_edges(self):
        src=self.cutout()
        out=src.copy()
        step=dict(op="liquify",silhouette=True,moves=[
            dict(start=[321/499,420/599],end=[316/499,420/599],radius=.1)])
        plan=dict(pipeline=pipeline.VERSION,scope={"whole":True},steps=[step])
        pipeline.validate(plan)
        grid=np.full((1024,1024),255,np.uint8)
        pipeline.apply_step(out,grid,None,None,step)
        self.assertEqual(np.flatnonzero(out[420,:,3]>=128)[-1],316)
        np.testing.assert_array_equal(out[:,:265],src[:,:265])
        for start,end in ((.5,.51),(.64,.8)):
            step["moves"][0].update(start=[start,.70],end=[end,.70])
            with self.assertRaises(ValueError):
                pipeline.apply_step(src.copy(),grid,None,None,step)
        with self.assertRaises(ValueError):
            pipeline.validate(dict(plan,steps=[step,dict(op="invert")]))

    def test_mixed_contour_proof_matches_standalone_replay(self):
        fx=fixture.AgentTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.addCleanup(fx.d.timeline.close)
        src=self.cutout()
        fx.d.local_frame.side_effect=lambda *_:(src.copy(),fx.g)
        points=Mock(scale=np.array(self.shape[::-1])-1)
        points.joints.return_value=self.pose
        fx.d.landmark_frame=Mock(return_value=points)
        plan=dict(pipeline=pipeline.VERSION,scope={"whole":True},steps=[
            dict(op="grade",ev=.1),dict(op="beauty",silhouette=True,adjust={"waist_width":-4})])
        book=nb.dispatch(fx.d,dict(action="build",id=fx.key,revision=0,plan=plan))
        data=dict(action="run",id=fx.key,revision=0,binding=book["metadata"]["changzhao"],cells=nb.sources(book))
        def run(cell,context):
            res=nb.dispatch(fx.d,dict(data,cell=cell),context=context)
            return json.loads(res["outputs"][0]["data"]["text/plain"])["metrics"]
        session={}
        self.assertEqual(run("step-1",session)["alpha_changed"],0)
        step=run("step-2",session)
        proof=run("review",session)
        self.assertEqual(proof["pixel_sha256"],step["pixel_sha256"])
        self.assertEqual(proof["contour"],step["contour"])
        self.assertGreater(proof["contour"]["lost"],0)
        self.assertEqual(proof["contour"]["alpha_outside"],0)
        self.assertEqual(proof,run("review",{}))

    def test_invalid_inputs_and_pose_confidence(self):
        for value in [None,{},{"jaw_width":True},{"eye_size":11},{"height":1},{"neck_length":float("nan")}]:
            with self.assertRaises(ValueError):
                bw.validate({"adjust":value})
        with self.assertRaises(ValueError):
            bw.Field(self.shape,[],self.pose,{"eye_size":2})
        self.pose[1][12]=.1
        with self.assertRaises(ValueError):
            self.field(waist_width=-3)
        self.pose[0][5,0]=602
        with self.assertRaises(ValueError):
            self.field(neck_length=3)
        self.assertFalse(bw.needs_pose(dict(op="beauty",adjust={"eye_size":2})))
        self.assertTrue(bw.needs_pose(dict(op="beauty",adjust={"waist_width":-2})))
        self.assertEqual(bw.Field(self.shape,None,None,{"eye_size":0}).zones,[])

