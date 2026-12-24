"""Read-only Agent analysis. Synthetic native-pixel and draft ownership checks."""
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import portrait_perception as pp
import test_agent_color as project


def face():
    p=np.tile([.5,.55],(68,1))
    angles=np.linspace(0,np.pi,17)
    p[:17]=np.stack([.5-.4*np.cos(angles),.42+.45*np.sin(angles)],axis=1)
    p[17:22]=[.31,.27]
    p[22:27]=[.69,.27]
    p[36:42]=[.31,.36]
    p[42:48]=[.69,.36]
    p[48:60]=[.5,.72]
    return dict(mode="detail",landmarks=p.tolist())


class PerceptionTests(unittest.TestCase):
    def setUp(self):
        self.grid=np.full((1024,1024),255,np.uint8)
        self.ids=np.full_like(self.grid,pp.FACE)
        self.img=np.full((400,400,3),170,np.uint8)
        self.rec=face()
        self.weight=self.grid.copy()

    def analyze(self,reference=None):
        return pp.analyze(self.img,self.grid,self.ids,self.weight,self.rec,reference)

    def test_shadow_occlusion_and_landmarks(self):
        self.img[160:180,90:155]=130
        eyes=self.analyze()["under_eye"]["by_landmark"]
        self.assertEqual(eyes["36"]["cheek_minus_under_y"],40)
        self.assertEqual(eyes["42"]["cheek_minus_under_y"],0)
        self.grid[:,:512]=0
        self.assertEqual(self.analyze()["under_eye"]["status"],"partial")
        self.rec=dict(landmarks=[],mode="locked")
        result=self.analyze()
        self.assertEqual(result["under_eye"]["status"],"insufficient")
        self.assertIsNone(result["facial_detail"]["dark_points"])

    def test_texture_and_reference(self):
        self.img=np.random.default_rng(17).integers(120,210,self.img.shape,np.uint8)
        ref=self.img.copy()
        self.assertEqual(self.analyze(ref)["facial_detail"]["texture_ratio"],1)
        self.img=cv2.GaussianBlur(ref,(11,11),2)
        report=self.analyze(ref)
        self.assertLess(report["facial_detail"]["texture_ratio"],.65)
        self.assertIn("check_detail_loss",[s["reason"] for s in pp.suggestions(report)])
        with self.assertRaises(ValueError):
            self.analyze(ref[:80])
        self.img.fill(120)
        self.assertIsNone(self.analyze(self.img)["facial_detail"]["texture_ratio"])

    def test_exclusion_and_alpha(self):
        self.img=np.dstack([self.img,np.full((400,400),255,np.uint8)])
        self.img[:100,:,3]=80
        self.grid[:,:512]=0
        report=self.analyze()
        self.img[:100,:,:3]=0
        self.img[:,:200,:3]=255
        self.assertEqual(report,self.analyze())
        self.assertEqual(report["exposure"]["pixels"],60000)
        report["suggestions"]=pp.suggestions(report)
        boxes,files=pp.crops(self.img,None,self.grid,report)
        self.assertTrue(files)
        for row in boxes:
            l,t,r,b=row["box"]
            with Image.open(BytesIO(base64.b64decode(files[row["current"]]))) as im:
                a=np.asarray(im)
            self.assertTrue((a[:max(0,100-t)]==[105,106,110]).all())
            self.assertTrue((a[:,:max(0,200-l)]==[105,106,110]).all())
        self.grid.fill(0)
        with self.assertRaises(ValueError):
            self.analyze()

    def test_dark_point_line_eye_and_highlight(self):
        self.img[20:75,220:290]=251
        self.img[144,124]=25
        self.img[211:282,135]=47
        self.img[240,259]=60
        report=self.analyze()
        detail=report["facial_detail"]
        self.assertEqual(detail["dark_points"],1)
        self.assertEqual(detail["peaks"]["dark_points"]["center"],[259,240])
        self.assertGreater(detail["highlight_fraction"],.01)
        self.assertIn("check_bright_skin",[s["reason"] for s in pp.suggestions(report)])

    def test_color_and_clipping(self):
        self.img[:50]=255
        self.img[-50:]=0
        self.img[50:350,:200]=[192,120,70]
        self.img[50:350,200:]=[170,135,141]
        self.ids[:,512:]=pp.BODY
        result=self.analyze()
        self.assertEqual(result["exposure"]["range_p95_p05"],255)
        self.assertEqual(result["exposure"]["near_black_fraction"],.125)
        self.assertGreater(result["skin"]["face_body_ab_gap"],8)
        self.assertIsNone(result["palette"]["background_gap_deg"]["hair"])
        self.assertIn("compare_skin_lighting",[s["reason"] for s in pp.suggestions(result)])
        json.dumps(result,allow_nan=False)

    def test_circular_palette(self):
        a=np.tile([[255,0,8],[255,8,0],[0,255,255]],(100,1)).astype(np.uint8)
        labels=np.tile([0,0,1],100)
        self.assertAlmostEqual(pp.palette(a,labels)["background_gap_deg"]["hair"],180,delta=2)


class HeadlessTests(unittest.TestCase):
    def test_scope_draft_and_stale_version(self):
        context=project.AgentTests()
        context.setUp()
        self.addCleanup(context.doCleanups)
        base=np.full((33,48,3),100,np.uint8)
        with patch("style_m14.metadata",return_value=({},{})),patch("style_m14.load",return_value=base), \
             patch("style_m14.frozen",return_value=({},(context.g,np.full_like(context.g,255)))):
            current=context.call("analyze",plan=dict(scope=dict(whole=True),protect=["face_skin"]))
            self.assertEqual(current["report"]["exposure"]["pixels"],24*33)
            p=context.candidate()
            handle=context.handle(p)
            d=context.call("analyze-draft",**handle)
            self.assertEqual(d["pixel_sha256"],p["metrics"]["pixel_sha256"])
            self.assertEqual(d["report"]["exposure"]["mean_rgb"],p["metrics"]["after"]["mean_rgb"])
            self.assertEqual(len(context.d.pipeline(context.key).history()),1)
            self.assertFalse(context.d.selections(context.key))
            with self.assertRaises(ValueError):
                context.call("analyze-draft",**dict(handle,owner="wrong"))
            context.call("accept",request_id="commit",**handle)
            with self.assertRaises(ValueError):
                context.call("analyze-draft",**handle)
            with self.assertRaises(ValueError):
                context.call("analyze",plan=dict(scope=dict(whole=True)))
