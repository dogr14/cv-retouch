"""Frozen evidence tests, no GPU model required."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import face_replay
import face_slim
import jaw_mesh
import portrait_pipeline
from test_face_slim import example


class JawTests(unittest.TestCase):
    def setUp(self):
        self.frame,self.grid,self.ctx=example()
        p=np.asarray(self.ctx["points"])*511
        center=p[6]
        tang=(p[7]-p[5])/np.linalg.norm(p[7]-p[5])
        normal=tang[::-1]*[1,-1]
        oval=np.zeros((21,2))
        oval[5:10]=center+np.arange(-2,3)[:,None]*tang*22
        self.ctx["mesh"]=dict(oval=oval.tolist(),presence_logit=10,sha256=jaw_mesh.MODEL["sha256"])
        y,x=np.indices((512,512))
        u=(x-center[0])*normal[0]+(y-center[1])*normal[1]
        self.frame[...,:3]=(110+18*np.tanh(u/6))[...,None]
        y,x=np.indices(self.grid.shape)
        self.grid[np.hypot(x-center[0]*2,y-center[1]*2)>100]=0
        self.step=dict(op="face_slim",version=jaw_mesh.VERSION,boundary="selected_jaw",
                       adjust=dict(jaw_width=-2,left=0))

    def test_no_implicit_upgrade_or_unsafe_scope(self):
        plan=dict(pipeline="portrait/1",scope=dict(region="face_skin"),steps=[self.step])
        with self.assertRaises(ValueError):
            portrait_pipeline.validate(plan)
        portrait_pipeline.validate(dict(plan,scope=dict(selection="a"*64)))
        with self.assertRaises(ValueError):
            face_slim.validate(dict(self.step,boundary=None))
        self.assertEqual(face_replay.runtime()["version"],"face_slim/1")

    def test_replay_and_direction(self):
        after=self.frame.copy()
        stats=face_slim.render(after,self.grid,self.ctx,self.step,tile=39)
        self.assertGreater(stats["changed"],0)
        self.assertLess(stats["controls"][0]["inverse_px"][0],0)
        self.assertGreater(stats["controls"][0]["inverse_px"][1],0)
        self.assertEqual(stats["fine_edges_changed"],0)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"frozen"
            face_replay.freeze(path,self.frame,after,self.grid,self.ctx,self.step,stats)
            with patch.object(jaw_mesh,"mesh",side_effect=AssertionError):
                np.testing.assert_array_equal(face_replay.replay(path,self.frame),after)

    def test_curve_replay_side_direction_and_tiles(self):
        s=dict(self.step,version=jaw_mesh.CURVE)
        self.assertEqual(face_replay.runtime(s["version"])["version"],s["version"])
        zero=self.frame.copy()
        face_slim.render(zero,self.grid,self.ctx,dict(s,adjust=dict(jaw_width=0)))
        np.testing.assert_array_equal(zero,self.frame)
        last=0
        for amount in (-.25,-1,-2,-3,3):
            frame=self.frame.copy()
            step=dict(s,adjust=dict(jaw_width=amount,left=0))
            stats=face_slim.render(frame,self.grid,self.ctx,step,tile=37)
            self.assertGreaterEqual(len(stats["controls"]),3)
            self.assertLessEqual(stats["max_motion_px"],.005*abs(amount)*.76*511+.001)
            if amount<0:
                self.assertGreaterEqual(stats["max_motion_px"],last)
                last=stats["max_motion_px"]
            for mark in stats["controls"]:
                self.assertGreater(mark["inverse_px"][0]*amount,0)
            with TemporaryDirectory() as tmp:
                path=Path(tmp)/"curve"
                face_replay.freeze(path,self.frame,frame,self.grid,self.ctx,step,stats)
                np.testing.assert_array_equal(face_replay.replay(path,self.frame),frame)

    def test_curve_cannot_jump_to_isolated_skin(self):
        step=dict(self.step,version=jaw_mesh.CURVE)
        point=np.array(self.ctx["points"][6])*1023
        x,y=np.rint(point).astype(int)
        self.grid[:,x+42:x+53]=0
        frame=self.frame.copy()
        face_slim.render(frame,self.grid,self.ctx,step)
        np.testing.assert_array_equal(frame[:,x//2+27:],self.frame[:,x//2+27:])
        invalid=dict(step,adjust=dict(jaw_width=-2))
        original=self.frame.copy()
        with self.assertRaises(ValueError):
            face_slim.render(self.frame,self.grid,self.ctx,invalid)
        np.testing.assert_array_equal(original,self.frame)

    def test_curve_normal_tracking_accepts_known_shift(self):
        from benchmark_curve import texture_shift
        rng=np.random.default_rng(4)
        src=rng.integers(0,256,size=(64,96,3),dtype=np.uint8)
        moved=np.roll(src,3,axis=1)
        xy=np.array([[24.,27.],[48.,33.],[71.,23.]])
        self.assertEqual(texture_shift(src,moved,xy,np.array([1.,0.])),[3.]*3)

    def test_curve_transparency_and_refusal(self):
        step=dict(self.step,version=jaw_mesh.CURVE)
        p=np.rint(np.asarray(self.ctx["points"])[6]*511).astype(int)
        x,y=p
        self.frame[y-4:y+4,x+18:x+23,3]=110
        after=self.frame.copy()
        face_slim.render(after,self.grid,self.ctx,step)
        np.testing.assert_array_equal(self.frame[...,3],after[...,3])
        np.testing.assert_array_equal(self.frame[self.frame[...,3]<255],after[self.frame[...,3]<255])
        with self.assertRaises(ValueError):
            face_slim.render(self.frame,self.grid,dict(self.ctx,mode="broad"),step)

    def test_curve_follows_bend_without_adding_strength(self):
        field=face_slim.CurveField()
        p=np.array([[30.,43.],[48.,40.],[66.,43.]])
        normals=np.array([[-.2,-.98],[0,-1],[.2,-.98]])
        normals/=np.linalg.norm(normals,axis=1,keepdims=True)
        field.zones.append((p,normals,-5.,34.))
        y,x=np.indices((96,96),np.float32)
        xx,yy=x.copy(),y.copy()
        field.displace(xx,yy,np.full_like(xx,60))
        self.assertLessEqual(float(np.hypot(xx-x,yy-y).max()),5.001)
        self.assertGreater(xx[43,30],30)
        self.assertLess(xx[43,66],66)
        self.assertAlmostEqual(xx[40,48],48,places=4)

    def test_missing_model_evidence_flat_surface_and_profile(self):
        for alteration in (dict(sha256="invalid"),dict(presence_logit=-1),dict(oval=[])):
            ctx=dict(self.ctx,mesh=dict(self.ctx["mesh"],**alteration))
            with self.assertRaises(ValueError):
                face_slim.render(self.frame,self.grid,ctx,self.step)
        with self.assertRaises(ValueError):
            jaw_mesh.attach(dict(self.ctx,mode="broad"),None,self.step)
        self.frame[...,:3]=128
        with self.assertRaisesRegex(ValueError,"连续可见"):
            face_slim.render(self.frame,self.grid,self.ctx,self.step)
