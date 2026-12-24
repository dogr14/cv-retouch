"""Model-free safety tests for the opt-in jaw shadow classifier."""
import unittest
from unittest.mock import patch
import numpy as np

import test_jaw_mesh
import face_guard
import face_slim
import jaw_shadow as js
from region_grade import LABELS


class ShadowTests(unittest.TestCase):
    def setUp(self):
        fixture=test_jaw_mesh.JawTests()
        fixture.setUp()
        self.frame,self.grid,self.ctx=fixture.frame,fixture.grid,fixture.ctx
        self.step=dict(fixture.step,version=js.VERSION)
        oval=np.array(self.ctx["mesh"]["oval"])
        oval[11:16]=oval[5:10][::-1]*[-1,1]+[511,0]
        self.ctx["mesh"]["oval"]=oval.tolist()
        tangent=oval[8]-oval[7]
        nx,ny=tangent[::-1]*[1,-1]/np.linalg.norm(tangent)
        def signed(n):
            y,x=(np.indices((n,n))+.5)*512/n-.5
            return (np.minimum(x,511-x)-oval[7,0])*nx+(y-oval[7,1])*ny
        self.labels=np.where(signed(1024)>0,LABELS.index("face_skin"),LABELS.index("body_skin"))
        self.frame[...,:3]=[147,110,90]+45*np.tanh(signed(512)/3)[...,None]
        self.frozen=js.freeze(self.ctx,self.labels)

    def test_contiguous_extension_requires_seed_and_respects_gaps(self):
        points=np.column_stack((np.arange(100),np.zeros(100)))
        seed=np.zeros(100,bool)
        eligible=np.ones_like(seed)
        seed[10:20]=True
        np.testing.assert_array_equal(js.extend_runs(seed,eligible,points,400),seed)
        seed[30:50]=True
        eligible[54]=False
        actual=js.extend_runs(seed,eligible,points,400)
        expected=seed.copy()
        expected[21:54]=True
        np.testing.assert_array_equal(actual,expected)
        seed[:20]=False
        actual=js.extend_runs(seed,eligible,points,400)
        self.assertEqual(np.flatnonzero(actual)[0],16)
        self.assertFalse(actual[54:].any())

    def test_broad_trough_vs_thin_strand(self):
        x=np.arange(49)
        for width,expected in ((4,True),(1,False)):
            y=100-16*np.exp(-.5*((x-15)/width)**2)+43/(1+np.exp(-(x-26)/2))
            samples=np.tile(y[:,None]+[32,-8,-18],(12,1,1)).astype(np.uint8)
            self.assertFalse(js.shadow_profiles(samples).any())
            self.assertTrue((js.broad_dip(samples)==expected).all())
            samples[:,29]=245
            self.assertFalse(js.broad_dip(samples).any())

    def test_v5_preserves_scope_identity_and_limits(self):
        import portrait_pipeline
        step=dict(self.step,version=js.EXTENDED)
        self.assertEqual(portrait_pipeline.describe()["face_slim_extended"]["version"],js.EXTENDED)
        with self.assertRaises(ValueError):
            face_slim.validate(dict(step,boundary=None))
        for width in (-3.25,3.25,.125):
            with self.assertRaises(ValueError):
                face_slim.validate(dict(step,adjust=dict(jaw_width=width)))
        out=self.frame.copy()
        face_slim.render(out,self.grid,self.frozen,dict(step,adjust=dict(jaw_width=0)))
        np.testing.assert_array_equal(out,self.frame)

    def test_strands_and_reversals(self):
        ramp=[147,110,90]+45*np.tanh(np.linspace(-4,4,41))[:,None]
        samples=np.tile(ramp,(16,1,1)).astype(np.uint8)
        self.assertTrue(js.shadow_profiles(samples).all())
        for value in (0,245):
            strand=samples.copy()
            strand[:,21]=value
            self.assertFalse(js.shadow_profiles(strand).any())
        self.assertFalse(js.shadow_profiles(samples[:,::-1]).any())
        self.assertFalse(js.shadow_profiles(np.where(samples>140,220,50).astype(np.uint8)).any())

    def test_semantic_crossing_and_occlusion(self):
        for key in ("6","10"):
            self.assertEqual(self.frozen["skin_crossings"][key],"ff"*32)
        for label in ("hair","accessories","clothes","background","face_skin"):
            labels=self.labels.copy()
            labels[labels==LABELS.index("body_skin")]=LABELS.index(label)
            self.assertEqual(js.freeze(self.ctx,labels)["skin_crossings"]["6"],"00"*32)
        with self.assertRaisesRegex(ValueError,"冻结"):
            face_slim.render(self.frame,self.grid,self.ctx,self.step)

    def test_only_selected_opaque_side_can_release(self):
        def count(adjust):
            view=face_guard.perceive(self.frame,self.grid,self.frozen,True,shadow=adjust)
            return view["released"].sum()
        with patch.object(face_guard,"fine_edges",lambda a,s:np.ones(a.shape[:2],bool)):
            self.assertGreater(count(self.step["adjust"]),0)
            self.assertEqual(count(dict(jaw_width=-2,right=0)),0)
            self.assertEqual(count(dict(jaw_width=0)),0)
            self.frame[...,3]=254
            self.assertEqual(count(self.step["adjust"]),0)

    def test_new_extremes_refuse_before_write(self):
        old=self.frame.copy()
        sample=face_slim.core.sample
        def clipped(*args):
            out=sample(*args)
            out[...,0][np.any(out!=old_crop,axis=2)]=255
            return out
        l,t,r,b=face_guard.perceive(old,self.grid,self.frozen,True)["box"]
        old_crop=old[t:b,l:r]
        with patch.object(face_slim.core,"sample",clipped),self.assertRaisesRegex(ValueError,"极值"):
            face_slim.render(self.frame,self.grid,self.frozen,self.step,tile=512)
        np.testing.assert_array_equal(old,self.frame)
