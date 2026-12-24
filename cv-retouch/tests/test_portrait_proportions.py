"""Projection math, optional landmarks and read-only notebook integration."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import time
import unittest
from unittest.mock import Mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import agent_notebook as nb
import portrait_pipeline as pp
import portrait_proportions as ratios
import test_agent_color as fixture


def frame(angle=0,scale=1):
    size=np.array([801,1001])
    rad=np.radians(angle)
    rotation=np.array([[np.cos(rad),np.sin(rad)],[-np.sin(rad),np.cos(rad)]])
    def project(xy):
        return ((xy-[400,350])@rotation*scale+[400,350])/(size-1)
    p=np.tile([400.,315.],(68,1))
    p[[0,5,8,11,16]]=[[300,300],[333,410],[400,460],[467,410],[500,300]]
    p[[19,20,23,24]]=[[345,270],[370,270],[430,270],[455,270]]
    p[[30,33,57]]=[[400,335],[400,365],[400,415]]
    p[36:42]=[355,305]
    p[42:48]=[445,305]
    p[[36,39,42,45]]=[[335,305],[375,305],[425,305],[465,305]]
    pose=np.zeros((133,2))
    pose[[5,6]]=[[600,560],[200,560]]
    return SimpleNamespace(mode="detail",scale=size-1,native_size=size,
                           ids=np.full((1024,1024),3,np.uint8),opaque=None,landmarks=project(p),
                           joints=Mock(return_value=(project(pose)*(size-1),np.ones(133))))


class RatioTests(unittest.TestCase):
    def setUp(self):
        self.source=frame()
        self.grid=np.full((1024,1024),255,np.uint8)

    def analyze(self,**opts):
        return ratios.measure(self.source,self.grid,opts)

    def test_native_geometry_rotation_and_scale(self):
        base=self.analyze()
        eyes=base["measurements"]["eyes"]
        self.assertEqual(eyes["gap_to_eye"],1.25)
        self.assertEqual(eyes["face_to_eye"],5)
        self.assertEqual(sum(eyes["segments_in_eye_widths"]),5)
        self.assertEqual(base["measurements"]["shoulders"],dict(face_to_shoulders=.5,chin_gap_to_shoulders=.25))
        self.assertEqual(base["measurements"]["jaw"]["width_to_face"],.67)
        self.assertIsNone(base["measurements"]["thirds"]["upper_px"])
        self.assertEqual(self.analyze(hairline=[.5,.175])["measurements"]["thirds"]["upper_to_middle"],1)
        self.source=frame(21,.8)
        rotated=self.analyze()
        self.assertEqual(base["plan"],rotated["plan"])
        self.assertEqual(rotated["measurements"]["eyes"]["gap_to_eye"],1.25)
        self.assertEqual(rotated["measurements"]["thirds"]["lower_to_middle"],1)
        self.assertEqual(rotated["measurements"]["shoulders"],base["measurements"]["shoulders"])
        self.assertEqual(base["plan"]["steps"][0]["adjust"],dict(eye_spacing=-1.5))
        pp.validate(base["plan"])

    def test_invalid_and_unavailable(self):
        for invalid in ([-1,.1],[.5,.8],[True,.5],[.5,float("nan")],[.97,.1],None):
            with self.assertRaises(ValueError):
                self.analyze(hairline=invalid)
        self.source.joints.side_effect=RuntimeError("GPU missing")
        face=self.analyze()
        self.assertIn("eyes",face["measurements"])
        self.assertNotIn("shoulders",face["measurements"])
        self.source.joints.reset_mock()
        for mode in ("broad","locked"):
            self.source.mode=mode
            self.assertIsNone(self.analyze()["plan"])
        self.source.joints.assert_not_called()
        self.source.mode="detail"
        self.source.landmarks[39]=self.source.landmarks[36]
        self.assertIsNone(self.analyze()["plan"])

    def test_protection_confidence_and_trial_cap(self):
        self.grid[303:325]=0
        self.assertIsNone(self.analyze()["plan"])
        self.grid.fill(255)
        pose,scores=self.source.joints.return_value
        pose[[5,6],1]=522
        plan=self.analyze()["plan"]
        self.assertEqual(len(plan["steps"]),2)
        self.assertIn("neck_length",plan["steps"][-1]["adjust"])
        scores[5]=.01
        self.assertNotIn("shoulders",self.analyze()["measurements"])
        self.source.landmarks[[5,11],0]=[.405,.595]
        self.source.landmarks[33,1]=.355
        self.assertEqual(len(self.analyze()["trials"]),2)
        self.source.opaque=np.zeros_like(self.grid,bool)
        self.assertIsNone(self.analyze()["plan"])

    def test_queue_and_report_only_notebook(self):
        ctx=fixture.AgentTests()
        ctx.setUp()
        self.addCleanup(ctx.doCleanups)
        self.addCleanup(ctx.d.timeline.close)
        ctx.d.landmark_frame=Mock(return_value=self.source)
        params=dict(id=ctx.key,revision=0)
        def build():
            return nb.dispatch(ctx.d,dict(params,action="build",template="proportions"))
        def submit(book,**fields):
            return ctx.d.timeline.submit(dict(params,action="submit",binding=book["metadata"]["changzhao"],
                                               cells=nb.sources(book),**fields))
        for mode,count in (("detail",4),("broad",2)):
            self.source.mode=mode
            book=build()
            self.assertEqual(len(book["cells"]),count)
            status=submit(book,mode="cell",cell="analysis")
            for _ in range(500):
                status=ctx.d.timeline.get(ctx.key,status["run"])
                if status["state"] not in ("queued","running"):
                    break
                time.sleep(.01)
            self.assertEqual(status["state"],"completed",status)
            done=ctx.d.timeline.get(ctx.key,status["run"],"notebook")
            out=done["cells"][1]["outputs"][0]["data"]
            self.assertEqual(bool(json.loads(out["text/plain"])["report"]["plan"]),count==4)
        with self.assertRaises(ValueError):
            submit(book,export_png=True)
        book["cells"][1]["source"]='{"action":"proportions","options":{"unknown":true}}'
        with self.assertRaises(ValueError):
            submit(book)
        ctx.d.local_frame.assert_not_called()
        self.assertFalse(ctx.d.colors.drafts)
        self.assertFalse(ctx.d.selections(ctx.key))
        self.assertEqual(len(ctx.d.pipeline(ctx.key).history()),1)
