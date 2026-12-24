"""Native color math, read-only candidates and revision-bound Agent transactions."""
import base64
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import color_agent
import color_ops as ops
import local_grade
import review_web as web


def curve(channel="rgb"):
    return dict(op="curves",channel=channel,points=[[0,0],[100,150],[255,255]])


def layer(*steps):
    return dict(color=ops.VERSION,steps=list(steps))


class MathTests(unittest.TestCase):
    def setUp(self):
        self.g=np.full((1024,1024),255,np.uint8)

    def test_endpoints_identity_channels_order(self):
        src=np.tile(np.arange(256,dtype=np.uint8)[None,:,None],(4,1,3))
        a=src.copy()
        self.assertEqual(ops.apply(a,self.g,layer(dict(op="curves",points=[[0,0],[255,255]]))),0)
        ops.apply(a,self.g,layer(curve("r")))
        np.testing.assert_array_equal(a[:,:,1:],src[:,:,1:])
        self.assertEqual(a[1,100,0],150)
        np.testing.assert_array_equal(a[:,[0,255]],src[:,[0,255]])
        invert=dict(op="curves",points=[[0,255],[255,0]])
        a,b=src.copy(),src.copy()
        ops.apply(a,self.g,layer(invert,curve()))
        ops.apply(b,self.g,layer(curve(),invert))
        self.assertFalse(np.array_equal(a,b))

    def test_wrap_and_neutrals(self):
        a=np.array([[[255,0,1],[255,1,0],[102,102,102],[0,0,255],[255,85,0]]],np.uint8)
        b=a.copy()
        step=dict(op="hsl",center=360,width=10,falloff=20,hue=120)
        ops.apply(b,self.g,layer(step))
        self.assertTrue(np.all(b[0,:2,1]==255))
        np.testing.assert_array_equal(a[0,2:4],b[0,2:4])
        self.assertTrue(85<int(b[0,4,1])<=255 and 0<int(b[0,4,0])<255)

    def test_opacity_mask_alpha_and_crop(self):
        src=np.full((130,200,4),[100,100,100,255],np.uint8)
        src[:5,:,3]=254
        self.g.fill(128)
        a=src.copy()
        p=layer(dict(curve(),opacity=.5))
        local_grade.apply(a,self.g,p)
        np.testing.assert_array_equal(a[:5],src[:5])
        self.assertEqual(a[8,8,0],113)
        crop=src[3:100,30:90].copy()
        local_grade.apply(crop,self.g,p,window=(130,200,3,30))
        np.testing.assert_array_equal(crop,a[3:100,30:90])

    def test_invalid_parameters(self):
        for p in [dict(curve(),points=[[0,0],[0,10],[255,255]]),
                  dict(curve(),points=[[1,0],[255,255]]),dict(curve(),opacity=True),
                  dict(curve(),channel="a"),dict(op="hsl",center=0,width=170,falloff=15),
                  dict(op="hsl",center=float("nan"),width=10),dict(op="unknown"),
                  dict(curve(),typo=1)]:
            with self.subTest(p=p),self.assertRaises(ValueError):
                ops.validate(layer(p))


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.key="a"*24
        self.recipe=self.root/"recipe.json"
        self.g=np.zeros((1024,1024),np.uint8)
        self.g[:,512:]=3
        maps=web.m14.save_maps(self.root,(self.g,np.full_like(self.g,255)))
        web.write_json(self.recipe,dict(digest="c"*64,maps=maps))
        self.d=self.desk("b")
        self.plan=dict(scope={"region":"background"},protect=["face_skin"],steps=[curve()])
        self.call("open")

    def desk(self,tag):
        d=web.Desk(self.root/tag,project=tag*32)
        d.items[self.key]=dict(detail=True,params=dict.fromkeys(web.AXES,20),base=web.BASE)
        d.paths[self.key]=(None,self.recipe,None)
        d.layer_stamp=Mock(return_value=(1,))
        d.local_frame=Mock(side_effect=lambda *_:(np.full((33,48,3),100,np.uint8),self.g))
        return d

    def call(self,action,revision=0,**args):
        if "revision" in color_agent.required(action):
            args["revision"]=revision
        return self.d.colors.dispatch(dict(action=action,id=self.key,**args))

    def candidate(self,plan=None):
        return self.call("preview",plan=self.plan if plan is None else plan)

    @staticmethod
    def handle(a):
        return dict(draft=a["draft"],owner=a["owner"])

    def test_same_baseline_one_commit_and_replay(self):
        a=self.candidate()
        b=self.candidate()
        self.assertEqual(a["metrics"],b["metrics"])
        self.assertEqual(self.d.selections(self.key),[])
        self.assertEqual(a["metrics"]["changed"],33*24)
        self.assertIsNone(a["metrics"]["before"]["skin_mean_rgb"])
        self.assertEqual(self.call("evaluate",**self.handle(b))["metrics"],a["metrics"])
        handle=dict(self.handle(b),request_id="write1")
        saved=self.call("accept",**handle)
        self.assertEqual(self.call("accept",**handle),saved)
        with self.assertRaises(ValueError):
            self.call("accept",**self.handle(a),request_id="stale")
        with self.assertRaises(ValueError):
            self.call("cancel",**self.handle(a),request_id="write1")
        self.assertEqual(len(self.d.pipeline(self.key).history()),2)
        self.assertEqual(len(self.d.selections(self.key)),1)
        flow=self.d.pipeline(self.key)
        view=flow.view(flow.read())
        grid=self.d.selection(self.key,saved["selection"])[1]
        self.assertFalse(grid[:,512:].any())
        _,local,_=self.d.local_job(dict(id=self.key,layers=flow.enabled(view)),baseline=flow.job(view))
        frame=self.d.local_frame()[0]
        result=local_grade.freeze(self.root,frame,local)
        replay=self.d.local_frame()[0]
        local_grade.render(replay,local_grade.restore(self.recipe,result),None)
        np.testing.assert_array_equal(frame,replay)
        self.assertEqual(self.call("undo",1,request_id="undo")["layers"],[])
        self.assertEqual(len(self.call("redo",2,request_id="redo")["layers"]),1)
        self.d.process_steps(dict(id=self.key,revision=3,action="toggle",kind="layers",index=0))
        report=self.call("inspect",4,plan=dict(scope=dict(whole=True)))["metrics"]
        self.assertEqual(report["baseline_sha256"],a["metrics"]["baseline_sha256"])

    def test_cancel_owner_expiry_and_project_boundary(self):
        a=self.candidate()
        h=self.handle(a)
        with self.assertRaises(ValueError):
            self.call("accept",request_id="x",**dict(h,owner="wrong"))
        other=self.desk("e")
        with self.assertRaises(ValueError):
            other.colors.dispatch(dict(id=self.key,action="accept",revision=0,request_id="x",**h))
        self.call("cancel",request_id="cancel",**h)
        self.assertEqual(len(self.d.pipeline(self.key).history()),1)
        self.assertFalse(self.d.selections(self.key))
        b=self.candidate()
        self.d.colors.drafts[b["draft"]]["created"]-=color_agent.TTL+1
        with self.assertRaises(ValueError):
            self.call("evaluate",**self.handle(b))

    def test_reject_invalid_scopes_and_gates(self):
        for scope in [{},dict(region="hair"),dict(whole=1),dict(selection="d"*64),dict(region="oops")]:
            with self.assertRaises(ValueError):
                self.candidate(dict(self.plan,scope=scope))
        for p in [dict(scope=dict(whole=True),steps=[curve()],limits=dict(max_skin_changed=0)),
                  dict(self.plan,steps=[dict(curve(),opacity=0)])]:
            a=self.candidate(p)
            with self.assertRaises(ValueError):
                self.call("accept",request_id="x",**self.handle(a))
        self.assertFalse(self.d.selections(self.key))

    def test_accept_uses_evaluated_snapshot(self):
        candidate=self.candidate()
        candidate["adjust"]["steps"][0]["points"][1][1]=5
        candidate["metrics"]["pixel_sha256"]="edited"
        saved=self.call("accept",request_id="snapshot",**self.handle(candidate))
        self.assertNotEqual(saved["pixel_sha256"],"edited")
        view=self.call("open")
        self.assertEqual(view["layers"][0]["adjust"]["steps"][0]["points"][1],[100,150])

    def test_protection_and_changed_source(self):
        mask=np.zeros_like(self.g)
        mask[:512]=1
        bits=base64.b64encode(np.packbits(mask)).decode()
        m=self.d.save_mask(dict(id=self.key,bits=bits))
        self.d.process_steps(dict(id=self.key,revision=0,action="protect",mask=m["mask"]))
        record=self.d.save_selection(dict(id=self.key,params=self.call("open")["params"],
                            name="soft",weights=base64.b64encode(np.full_like(mask,128)).decode()))
        plan=deepcopy(self.plan)
        plan["scope"]=record
        a=self.call("preview",1,plan=plan)
        self.assertEqual(a["metrics"]["after"]["mean_rgb"],[125,125,125])
        self.assertEqual(a["metrics"]["protected_changed"],0)
        self.assertLess(a["metrics"]["changed"],33*24)
        self.d.layer_stamp.return_value=(2,)
        with self.assertRaises(ValueError):
            self.call("accept",1,request_id="blocked",**self.handle(a))
