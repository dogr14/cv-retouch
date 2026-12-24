"""Synthetic, model-free deterministic tests for face_slim/1."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import agent_timeline
import face_guard as guard
import face_slim as slim
import face_replay
import local_grade
import portrait_pipeline as pp
import test_agent_color as fixture


def example(n=512):
    p=np.tile([.5,.5],(68,1))
    t=np.linspace(0,np.pi,17)
    p[:17]=np.c_[.5-.38*np.cos(t),.29+.55*np.sin(t)]
    for i,j,x,y,a,b in [(17,22,.35,.25,.06,.01),(22,27,.65,.25,.06,.01),
                         (27,36,.5,.47,.04,.05),(36,42,.35,.35,.06,.02),
                         (42,48,.65,.35,.06,.02),(48,68,.5,.62,.085,.025)]:
        t=np.arange(j-i)*2*np.pi/(j-i)+np.pi
        p[i:j]=np.c_[x+a*np.cos(t),y+b*np.sin(t)]
    ctx=dict(source=dict(width=n,height=n),score=.88,mode="detail",models=guard.MODELS.copy(),points=p.tolist())
    a=np.random.default_rng(7).integers(20,151,(n,n,4),np.uint8)
    a[...,3]=255
    return a,np.full((1024,1024),255,np.uint8),ctx


def step(**adjust):
    return dict(op="face_slim",version="face_slim/1",adjust=adjust)


def stroke(kind="push",**args):
    return dict(dict(kind=kind,path=[[.27,.68],[.28,.68]],radius=15,strength=60,feather=80),**args)


class Geometry(unittest.TestCase):
    def setUp(self):
        self.a,self.g,self.c=example()

    def apply(self,s,**kwargs):
        result=self.a.copy()
        report=slim.render(result,self.g,self.c,s,**kwargs)
        return result,report

    def test_registry_bounds_and_zero(self):
        base=step(**{k:v["identity"] for k,v in slim.PARAMS.items()})
        np.testing.assert_array_equal(self.a,self.apply(base)[0])
        for k,spec in slim.PARAMS.items():
            lo,hi=spec["range"]
            for val in (lo,hi):
                with self.subTest(k=k,val=val):
                    _,info=self.apply(step(**{k:val}))
                    if k not in ("left","right"):
                        self.assertGreater(info["changed"],0)
                        dx,dy=info["controls"][0]["inverse_px"]
                        signed=dy if k=="cheekbone_height" else -dy if k=="chin_length" else dx
                        self.assertGreater(signed*val,0)
            for val in (True,None,float("nan"),lo-1,hi+1,lo+spec["step"]/2):
                with self.assertRaises(ValueError):
                    slim.validate(step(**{k:val}))

    def test_sides_and_mesh(self):
        for left in [0,100]:
            result,info=self.apply(step(jaw_width=-2,left=left,right=100-left))
            self.assertEqual(info["controls"][0]["index"],11 if left else 5)
            changed=np.any(self.a!=result,axis=2)
            self.assertGreater(changed.sum(),100)
            self.assertFalse((changed[:,:256] if left else changed[:,256:]).any())
            self.assertGreater(info["min_det"],.52)
            self.assertLess(info["max_shear"],.55)

    def test_opaque_hair_accessories_collar_and_features(self):
        labels=np.full_like(self.g,guard.FACE)
        for i,key in enumerate(("hair","accessories","clothes","background","body_skin")):
            labels[705:755,324+i*8:332+i*8]=guard.LABELS.index(key)
        self.g=guard.face_grid(labels,self.g)
        self.a[317:329,174:180,3]=125
        self.a[317:329,172:174,3]=0
        self.a[331:339,182:186,:3]=230
        after,info=self.apply(step(jaw_width=-2))
        self.assertGreater(info["changed"],0)
        fixed=(pp.native(self.a,self.g)==0)
        area=guard.features(np.array(self.c["points"])*511,np.array([512,512]))
        fixed|=pp.native(self.a,area)>0
        np.testing.assert_array_equal(self.a[fixed],after[fixed])
        np.testing.assert_array_equal(self.a[...,3],after[...,3])

    def test_no_guess_and_atomic_rejection(self):
        for options in (dict(mode="broad"),dict(score=.01),dict(models={}),dict(points=[])):
            with self.assertRaises(ValueError):
                slim.render(self.a,self.g,dict(self.c,**options),step(face_width=-1))
        bad=deepcopy(self.c)
        bad["points"][30][0]=.2
        with self.assertRaises(ValueError):
            slim.render(self.a,self.g,bad,step(jaw_width=-1))
        self.g[:,:480]=0
        before=self.a.copy()
        with self.assertRaisesRegex(ValueError,"遮挡"):
            slim.render(self.a,self.g,self.c,step(jaw_width=-2))
        np.testing.assert_array_equal(before,self.a)

    def test_brush_freeze_repeat_and_safety(self):
        push=stroke(path=[[.265,.68],[.275,.68],[.28,.68]])
        freeze=stroke("freeze",path=[[.28,.68],[.28,.72]],strength=100,radius=5,feather=60)
        s=dict(step(),strokes=[push])
        x,y=round(.28*511),round(.68*511)
        first,_=self.apply(s)
        self.assertFalse(np.array_equal(first[y,x],self.a[y,x]))
        protected,stats=self.apply(dict(s,strokes=[push,freeze]))
        self.assertGreater(stats["changed"],0)
        np.testing.assert_array_equal(protected[y,x],self.a[y,x])
        np.testing.assert_array_equal(first,self.apply(s,tile=27)[0])
        np.testing.assert_array_equal(self.a,self.apply(dict(s,strokes=[stroke(strength=0)]))[0])
        for bad in (stroke(feather=24),stroke(radius=5.2),stroke(strength=101),stroke(path=[[0,0]]),
                    stroke(path=[[.27,.68],[.1,.68]]),stroke("paint")):
            with self.assertRaises(ValueError):
                self.apply(dict(s,strokes=[bad]))
        with self.assertRaises(ValueError):
            self.apply(dict(s,strokes=[push]*17))

    def test_resolution_and_tile_seams(self):
        for n in (320,649,1152):
            self.a,self.g,self.c=example(n)
            s=step(jaw_width=-2)
            a,info=self.apply(s,tile=43)
            b,other=self.apply(s,tile=2048)
            np.testing.assert_array_equal(a,b)
            self.assertEqual(info,other)
            self.assertGreater(info["max_motion_px"],n*.005)

    def test_offline_hashes_and_local_recipe(self):
        s=step(jaw_width=-1)
        after,stats=self.apply(s)
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"frozen"
            face_replay.freeze(folder,self.a,after,self.g,self.c,s,stats)
            np.testing.assert_array_equal(after,face_replay.replay(folder,self.a))
            p=dict(context=self.c,face_slim=s)
            record=local_grade.freeze(root,self.a.copy(),[(self.g,dict(adjust=p))])
            restored=local_grade.restore(root/"recipe.json",record)
            result=self.a.copy()
            local_grade.render(result,restored,None)
            np.testing.assert_array_equal(after,result)
            with self.assertRaises(ValueError):
                face_replay.replay(folder,after)
            with patch.dict(guard.MODELS,pose="other"),self.assertRaises(ValueError):
                face_replay.replay(folder,self.a)
            Image.fromarray(self.g-1).save(folder/"scope.png")
            with self.assertRaises(ValueError):
                face_replay.replay(folder,self.a)

    def test_selected_jaw_contact_requires_local_evidence(self):
        s=dict(step(jaw_width=-2,left=0),boundary="selected_jaw")
        plan=dict(pipeline=pp.VERSION,scope={"region":"face_skin"},steps=[s])
        with self.assertRaises(ValueError):
            pp.validate(plan)
        pp.validate(dict(plan,scope={"selection":"d"*64}))
        with self.assertRaises(ValueError):
            self.apply(s)  # whole picture
        with self.assertRaises(ValueError):
            slim.validate(dict(s,strokes=[stroke()]))
        labels=np.full_like(self.g,guard.FACE)
        with self.assertRaises(ValueError):
            guard.face_grid(labels,self.g,True)
        x,y=np.rint(np.array(self.c["points"][6])*1023).astype(int)
        labels[y:]=guard.LABELS.index("body_skin")
        labels[:,x+50:]=guard.LABELS.index("clothes")
        self.g.fill(0)
        self.g[y-100:y+100,x-90:x+90]=255
        self.g=guard.face_grid(labels,self.g,True)
        after,stats=self.apply(s)
        outside=pp.native(self.a,self.g)==0
        np.testing.assert_array_equal(self.a[outside],after[outside])
        self.assertLess(stats["contour_inverse_px"][6][0],-1)
        self.assertEqual(stats["contour_inverse_px"][10],[0,0])
        with self.assertRaises(ValueError):
            self.apply(dict(s,adjust=dict(jaw_width=-2)))

    def test_shear_rejection_keeps_input(self):
        before=self.a.copy()
        with self.assertRaisesRegex(ValueError,"剪切"):
            slim.render(self.a,self.g,self.c,dict(step(),strokes=[stroke(feather=25,strength=100)]*5))
        np.testing.assert_array_equal(self.a,before)

    def test_version_and_pipeline_restrictions(self):
        for s in [dict(step(),version="other"),step(bad=2),dict(step(),silhouette=True),
                  dict(step(),prevent_clipping=True),dict(step(),scope={"smart":{"part":"face"}})]:
            with self.assertRaises(ValueError):
                pp.validate(dict(pipeline=pp.VERSION,scope={"whole":True},steps=[s]))
        with self.assertRaises(ValueError):
            pp.validate(dict(pipeline=pp.VERSION,scope={"whole":True},steps=[step(),step()]))
        with self.assertRaises(ValueError):
            pp.apply_step(self.a,self.g,None,None,step(jaw_width=-1))


class Records(unittest.TestCase):
    def test_no_cached_face_and_revisions(self):
        fx=fixture.AgentTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        a,g,c=example()
        d=fx.d
        d.local_frame.side_effect=lambda *_:(a.copy(),g)
        s=step(jaw_width=-2)
        plan=dict(pipeline=pp.VERSION,scope=dict(region="face_skin"),steps=[s])
        data=dict(id=fx.key,action="submit",plan=plan,revision=0)
        _,job=agent_timeline.prepare(d,data)
        self.assertTrue(all(row["force"] for row in job["cells"]))
        plan["steps"]=[step(jaw_width=-1)]
        _,other=agent_timeline.prepare(d,data)
        self.assertNotEqual(job["cells"][-1]["token"],other["cells"][-1]["token"])
        flow=d.pipeline(fx.key)
        with patch("style_m14.metadata",return_value=({},{})),patch("style_m14.frozen",
                return_value=({},(np.full_like(g,guard.FACE),g))),patch("face_guard.context",return_value=c):
            saved=flow.mutate(dict(action="face_slim",revision=0,step=s))
            self.assertEqual(saved["layers"][0]["adjust"]["face_slim"],s)
            with self.assertRaises(ValueError):
                flow.mutate(dict(action="face_slim",revision=0,step=s))
            self.assertFalse(flow.mutate(dict(action="undo",revision=1))["layers"])
            self.assertEqual(flow.mutate(dict(action="redo",revision=2))["layers"],saved["layers"])
            with self.assertRaises(ValueError):
                flow.mutate(dict(action="face_slim",revision=3,step=step(jaw_width=4)))
            self.assertEqual(flow.read()["revision"],3)
