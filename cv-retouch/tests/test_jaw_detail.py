"""Deterministic tests for M5.1. No model downloads or private inputs."""
import base64
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import test_jaw_shadow
import test_agent_color
import agent_jaw
import audit_jaw_edges
import jaw_auto
import jaw_detail as detail
from region_grade import LABELS


class LocalParsingTests(unittest.TestCase):
    def setUp(self):
        self.fx=test_jaw_shadow.ShadowTests()
        self.fx.setUp()

    def test_projection_preserves_source_aspect_and_pixel_centres(self):
        size=np.array([2048,4096])
        mat=np.array([[0.,.125,0.],[-.25,0.,511.]])
        y,x=np.indices((512,512),dtype=np.float32)
        pos=detail.project(np.stack([x,y,x+y],axis=2),mat,size)
        for i,j in [(45,580),(512,511),(900,83)]:
            src=(np.array([i,j])+.5)*size/1024-.5
            np.testing.assert_allclose(pos[j,i,:2],mat@np.r_[src,1],atol=.04)
        mat,span=detail.transform(self.fx.ctx)
        p=np.array(self.fx.ctx["points"])[[0,16]]*511
        projected=p@mat[:,:2].T+mat[:,2]
        np.testing.assert_allclose(projected[1]-projected[0],[512/2.1,0],atol=1e-6)

    def test_independent_luminance_crossing(self):
        y=np.indices((100,120))[0]
        line=[(12,50),(60,50),(105,50)]
        def edge(at):
            return np.repeat(np.where(y<at,165,75).astype(np.uint8)[:,:,None],3,axis=2)
        for d in (-3,0,4):
            measured=audit_jaw_edges.measure(edge(50),edge(50-d),line)
            self.assertEqual(measured["measured"],33)
            self.assertAlmostEqual(measured["median"],d,places=2)
        flat=np.full_like(edge(50),120)
        self.assertFalse(audit_jaw_edges.measure(flat,flat,line)["measured"])

    def test_only_existing_skin_is_eligible(self):
        labels=self.fx.labels.astype(np.uint8)
        labels[:,:6]=np.arange(6,dtype=np.uint8)
        saved=labels.copy()
        probs=np.zeros((*labels.shape,3),np.float32)
        probs[:,:,0]=1
        probs[:10,10:20]=[0,1,0]
        probs[10:20,10:20]=[.8,0,.2]
        probs[20:30,10:20]=[.25,.25,0]
        out=detail.refine(labels,probs)
        np.testing.assert_array_equal(labels,saved)
        for k in ("background","hair","clothes","accessories"):
            mask=labels==LABELS.index(k)
            self.assertTrue((out[mask]==labels[mask]).all())
        self.assertEqual(out[2,12],LABELS.index("body_skin"))
        self.assertEqual(out[12,12],LABELS.index("hair"))
        self.assertEqual(out[22,12],LABELS.index("background"))
        with self.assertRaises(ValueError):
            detail.refine(labels,np.zeros_like(probs))

    def test_thin_strands_survive_grid_projection(self):
        f=self.fx
        x,y=np.rint(f.ctx["mesh"]["oval"][7]).astype(int)
        for color in (20,245):
            frame=np.full_like(f.frame,100)
            frame[y,x-20:x+20,:3]=color
            guard=detail.native_guards(frame,f.ctx,detail.transform(f.ctx)[1])
            self.assertTrue(guard[y*2,x*2])
            self.assertFalse(guard[0,0])

    def test_detection_never_overrides_manual_or_excluded(self):
        f=self.fx
        labels=f.labels.copy()
        manual=np.zeros((1024,1024),np.uint8)
        manual[:,:512]=255
        guard=np.zeros_like(manual,bool)
        prepared=(labels,guard,{"parser":"zoom6"})
        result,grid,report=jaw_auto.preview(f.frame,labels,f.ctx,"right",manual=manual,detail=prepared)
        self.assertEqual(report["source"],"assisted")
        self.assertTrue((grid<=manual).all())
        np.testing.assert_array_equal(result[:,256:],f.frame[:,256:])
        with self.assertRaises(ValueError):
            jaw_auto.preview(f.frame,labels,f.ctx,"right",manual=manual,blocked=grid>0,detail=prepared)
        with self.assertRaises(ValueError):
            jaw_auto.preview(f.frame,labels,f.ctx,"right",detail=(labels,grid>0,{}))

    def test_model_absent_or_invalid_cannot_fallback(self):
        f=self.fx
        with TemporaryDirectory() as tmp,patch.object(detail,"MODELS",Path(tmp)),patch.object(detail,"predict") as predict:
            with self.assertRaisesRegex(ValueError,"缺少"):
                detail.prepare(f.frame,f.labels,f.ctx,"face19")
            (Path(tmp)/"research-face-resnet18-v2.onnx").write_bytes(b"bad data")
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                detail.prepare(f.frame,f.labels,f.ctx,"face19")
            with self.assertRaises(ValueError):
                detail.prepare(f.frame,f.labels,f.ctx,"unknown")
            predict.assert_not_called()

    def test_service_only_requests_explicit_local_parser(self):
        f=self.fx
        fx=test_agent_color.AgentTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.addCleanup(fx.d.timeline.close)
        req=dict(id=fx.key,revision=0,side="right")
        guard=np.zeros_like(f.labels,bool)
        with patch("style_m14.metadata",return_value=({},{})), \
             patch("style_m14.frozen",return_value=(f.ctx,(f.labels,None))), \
             patch("face_guard.for_step",return_value=f.ctx), \
             patch("color_agent.compose",return_value=f.frame), \
             patch.object(detail,"prepare",return_value=(f.labels,guard,{"parser":"zoom6"})) as parse:
            self.assertEqual(agent_jaw.request(fx.d,req)["parser"],"frozen")
            parse.assert_not_called()
            res=agent_jaw.request(fx.d,dict(req,parser="zoom6"))
            self.assertEqual(res["state"],"review")
            self.assertEqual(res["inference"]["parser"],"zoom6")
            self.assertEqual(parse.call_count,1)
            with Image.open(BytesIO(base64.b64decode(res["files"]["guard"]))) as im:
                self.assertEqual(im.size,(1024,1024))
            self.assertEqual(fx.d.pipeline(fx.key).read()["revision"],0)
