"""Synthetic jaw regression and loopback client. No user photo, GPU or network service required."""
import base64
from io import BytesIO
from threading import Thread
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image

import test_jaw_shadow
import test_agent_color
import jaw_auto
import agent_jaw
import review_web
from region_grade import LABELS


class JawAutoTests(unittest.TestCase):
    def setUp(self):
        f=test_jaw_shadow.ShadowTests()
        f.setUp()
        self.f=f

    def preview(self,side="right",**kwargs):
        f=self.f
        return jaw_auto.preview(f.frame,f.labels,f.ctx,side,**kwargs)

    def test_sides_and_read_only(self):
        before=self.f.frame.copy()
        for side in jaw_auto.SIDES:
            after,grid,report=self.preview(side)
            self.assertGreater(report["mesh_inward"],10)
            self.assertEqual(report["source"],"automatic")
            self.assertGreater(report["changed"],0)
            self.assertEqual(grid.shape,(1024,1024))
            self.assertTrue(np.array_equal(before,self.f.frame))
            self.assertFalse(np.array_equal(after,before))
        for v in [0,-4,-1.1,True]:
            with self.assertRaises(ValueError):
                jaw_auto.step_for("left",v)

    def test_guard_and_hair(self):
        _,original,_=self.preview()
        with self.assertRaises(ValueError):
            self.preview(blocked=original>0)
        with self.assertRaises(ValueError):
            self.preview(manual=np.zeros_like(original))
        y,x=np.argwhere(original>0)[0]
        self.f.labels[y,x]=LABELS.index("hair")
        try:
            _,protected,_=self.preview()
        except ValueError:
            return
        self.assertFalse(protected[max(y-10,0):y+10,max(x-10,0):x+10].any())

    def test_texture_measurement(self):
        a=np.random.default_rng(12).integers(0,255,(64,64,3),dtype=np.uint8)
        pts=np.array([[32,32],[1,1]])
        normals=np.array([[1,0],[1,0]])
        self.assertEqual(jaw_auto.track(a,np.roll(a,3,axis=1),pts,normals),[3.,None])
        a[:]=100
        self.assertEqual(jaw_auto.track(a,a,pts,normals),[None,None])

    def test_saved_mask_loopback(self):
        fx=test_agent_color.AgentTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        desk=fx.d
        self.addCleanup(desk.timeline.close)
        flow=desk.pipeline(fx.key)
        view=flow.view(flow.current(0))
        grid=np.full((1024,1024),255,np.uint8)
        grid[:,512:]=0
        record=desk.save_selection(dict(flow.job(view),name="manual",weights=base64.b64encode(grid).decode()))
        srv=review_web.bind_server(0,False)
        srv.desk=desk
        self.addCleanup(srv.server_close)
        Thread(target=srv.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(srv.shutdown)
        f=self.f
        query=dict(record,id=fx.key,revision=0,side="right")
        with patch("style_m14.metadata",return_value=({},{})), \
             patch("style_m14.frozen",return_value=(f.ctx,(f.labels,None))), \
             patch("face_guard.for_step",return_value=f.ctx), \
             patch("color_agent.compose",return_value=f.frame):
            result=agent_jaw.call(srv.server_port,"agent-jaw",query)
            self.assertEqual(result["state"],"review")
            self.assertEqual(result["report"]["source"],"assisted")
            mask=np.asarray(Image.open(BytesIO(base64.b64decode(result["files"]["selection"]))))
            self.assertFalse(mask[:,512:].any())
            other=agent_jaw.call(srv.server_port,"agent-jaw",dict(query,side="left"))
            self.assertEqual(other["state"],"unchanged")
            self.assertNotIn("files",other)
            with self.assertRaises(ValueError):
                agent_jaw.call(srv.server_port,"agent-jaw",dict(query,revision=1))
        self.assertEqual(len(desk.selections(fx.key)),1)
        self.assertEqual(flow.read()["revision"],0)
