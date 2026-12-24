"""Mixed native review steps, isolated from any production project."""
import base64
import hashlib
import json
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

import test_agent_color as fixture
import agent_notebook as nb
import portrait_pipeline as pp


class PortraitTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixture.AgentTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.d=self.fx.d
        self.addCleanup(self.d.timeline.close)
        self.key=self.fx.key
        self.img=np.random.default_rng(42).integers(25,230,(96,160,4),dtype=np.uint8)
        self.img[...,3]=255
        self.img[:5,:,3]=128
        self.img[30:40,95:105,:3]=35
        self.d.local_frame.side_effect=lambda *_:(self.img.copy(),np.full_like(self.fx.g,255))
        self.plan=dict(pipeline=pp.VERSION,scope={"whole":True},protect=["background"],steps=[
            dict(op="frequency",low=.5,high=.1),dict(op="smooth"),
            dict(op="local",sculpt=30),dict(op="heal",spots=[[.64,.38,3]]),
            dict(op="clone",spots=[[.7,.6,4]],dx=12,dy=2),
            dict(op="liquify",moves=[dict(start=[.72,.38],end=[.73,.39],radius=.22)]),
            dict(op="color",steps=[fixture.curve("b")]),dict(op="unsharp",amount=.3)])
        self.params=dict(id=self.key,revision=0)
        self.session={}

    def book(self):
        return nb.dispatch(self.d,dict(self.params,action="build",plan=self.plan))

    def run_cell(self,book,key,context=None):
        data=dict(self.params,action="run",binding=book["metadata"]["changzhao"],cells=nb.sources(book),cell=key)
        outputs=nb.dispatch(self.d,data,context=context)["outputs"]
        return json.loads(outputs[0]["data"]["text/plain"]),outputs[1:]

    def submit(self,**options):
        job=self.d.timeline.submit(dict(self.params,action="submit",plan=self.plan,**options))
        for _ in range(500):
            current=self.d.timeline.get(self.key,job["run"])
            if current["state"] not in ("queued","running","stopping"):
                return current
            time.sleep(.01)
        self.fail("timeline timeout")

    def test_chain_standalone_proof_and_rgba(self):
        book=self.book()
        previous=None
        for i,step in enumerate(self.plan["steps"],1):
            with self.subTest(op=step["op"]):
                data,_=self.run_cell(book,"step-"+str(i),self.session)
                report=data["metrics"]
                self.assertTrue(report["passed"])
                self.assertGreater(report["changed"],0)
                if previous:
                    self.assertEqual(report["baseline_sha256"],previous)
                previous=report["pixel_sha256"]
        proof,images=self.run_cell(book,"review",self.session)
        standalone,again=self.run_cell(book,"review")
        self.assertEqual(previous,proof["metrics"]["pixel_sha256"])
        self.assertEqual(standalone["metrics"],proof["metrics"])
        self.assertEqual(again,images)
        frame=self.session["portrait"].frame
        np.testing.assert_array_equal(frame[:,:80],self.img[:,:80])
        np.testing.assert_array_equal(frame[:5],self.img[:5])
        np.testing.assert_array_equal(frame[...,3],self.img[...,3])
        self.assertEqual(len(self.d.pipeline(self.key).history()),1)
        self.assertFalse(self.d.selections(self.key))
        self.assertFalse(self.d.colors.drafts)

    def test_invalid_plans_before_render(self):
        self.plan["steps"]=[]
        for step in [dict(op="heal"),dict(op="clone",dx=1,dy=2),dict(op="heal",mask="file.png"),
                     dict(op="heal",spots=[[2,0,12]]),dict(op="frequency",low=True),dict(op="smooth",radius=0),
                     dict(op="liquify",moves=[]),dict(op="grade",warmth=500),dict(op="unknown"),
                     dict(op="color",steps=[dict(op="clone")]),dict(op="curves",points=[[1,1],[0,0]]),
                     dict(op="local",scope=dict(whole=False)),dict(op="invert",prevent_clipping="false"),
                     dict(op="invert",scope={"smart":{"part":"hair","id":"evil"}})]:
            with self.subTest(step=step),self.assertRaises(ValueError):
                self.plan["steps"]=[step]
                self.book()
        self.d.local_frame.assert_not_called()

    def test_limits_protection_and_bad_warp(self):
        self.plan.update(limits=dict(max_new_clipped=0),steps=[dict(op="dodge",ev=2)])
        with self.assertRaisesRegex(ValueError,"max_new_clipped"):
            self.run_cell(self.book(),"review")
        self.plan["steps"][0].update(prevent_clipping=True)
        m,_=self.run_cell(self.book(),"step-1")
        self.assertEqual(m["metrics"]["new_clipped"],0)
        self.assertGreater(m["metrics"]["prevented_clipped_channels"],0)
        for step in [dict(op="invert",scope=dict(region="background")),
                     dict(op="clone",spots=[[.63,.7,3]],dx=120,dy=0),
                     dict(op="clone",spots=[[.75,.5,2]],dx=0,dy=-46),
                     dict(op="liquify",moves=[dict(start=[.6,.5],end=[.7,.5],radius=.2)])]:
            self.plan["steps"]=[step]
            with self.subTest(step=step),self.assertRaises(ValueError):
                self.run_cell(self.book(),"review")

    def test_catalog_and_filters(self):
        self.assertEqual(pp.describe()["pipeline"],"portrait/1")
        for step in [dict(op="tone",preset="warm"),dict(op="grade",ev=.25),dict(op="levels",gamma=1.2),
                     dict(op="tool",tool="dodge",opacity=75,strength=20,feather=1,blend="normal"),
                     dict(op="reshape",width=1,angle=10),
                     dict(op="curves",points=[[0,0],[128,146],[255,255]]),
                     dict(op="grayscale"),dict(op="blur"),dict(op="high_pass",blend="soft_light"),
                     dict(op="invert"),dict(op="burn",ev=.2),dict(op="local",smooth=30)]:
            self.plan["steps"]=[step]
            with self.subTest(step=step):
                summary,_=self.run_cell(self.book(),"review")
                self.assertGreater(summary["metrics"]["changed"],0)

    def test_queue_cache_and_references(self):
        raw=self.d.colors.dispatch
        self.d.colors.dispatch=lambda p:dict(report={},files={}) if p["action"]=="analyze" else raw(p)
        self.plan["steps"]=self.plan["steps"][:2]
        first=self.submit()
        self.assertEqual(first["state"],"completed",first)
        self.assertEqual([r["state"] for r in self.submit()["cells"]],["cached"]*5)
        self.plan["steps"][1]["texture"]=.3
        with patch.object(pp,"apply_step",wraps=pp.apply_step) as render:
            changed=self.submit()
            self.assertEqual([r["state"] for r in changed["cells"]],["cached"]*3+["completed"]*2)
            self.assertEqual(render.call_count,1)
        self.d.timeline.native=pp.NativeCache()
        rerun=self.submit(mode="from",cell="step-2")
        a=self.d.timeline.get(self.key,changed["run"],"review")["outputs"]
        b=self.d.timeline.get(self.key,rerun["run"],"review")["outputs"]
        self.assertEqual(a[1:],b[1:])
        self.plan["steps"][1]["protect"]=["b"*64]
        self.assertEqual(self.submit()["state"],"failed")
        self.assertEqual(self.submit(mode="cell",cell="step-1")["state"],"completed")
        self.assertTrue(self.d.timeline.get(self.key,first["run"],"review")["outputs"])

    def test_png_export_requires_explicit_final_proof(self):
        self.plan["steps"]=[dict(op="grade",ev=.1)]
        preview=self.submit(mode="cell",cell="review")
        self.assertEqual(preview["state"],"completed")
        self.assertFalse(self.d.published(preview["run"]))
        for options in (dict(export_png="true"),dict(export_png=True,cell="step-1",mode="cell")):
            with self.assertRaises(ValueError):
                self.submit(**options)
        raw=self.d.colors.dispatch
        self.d.colors.dispatch=lambda p:dict(report={},files={}) if p["action"]=="analyze" else raw(p)
        for attempt in range(2):
            job=self.submit(export_png=True)
            self.assertEqual(job["state"],"completed",job.get("error"))
            self.assertEqual(job["cells"][-1]["state"],"completed")
            self.assertEqual(job["cells"][-2]["state"],"cached" if attempt else "completed")
            run=job["run"]
            self.assertTrue(self.d.published(run))
            self.assertEqual(job["png"],self.d.prefix+"/export/"+run+"/retouched.png")
            folder=self.d.store/"exports"/run
            read=lambda name:json.loads((folder/name).read_text(encoding="utf-8"))
            self.assertEqual(read("retouch.ipynb"),self.d.timeline.get(self.key,run,"notebook"))
            self.assertEqual(read("recipe.json"),self.plan)
            metrics=read("profile.json")["metrics"]
            with Image.open(folder/"retouched.png") as image:
                self.assertEqual(hashlib.sha256(np.asarray(image)).hexdigest(),metrics["pixel_sha256"])
                np.testing.assert_array_equal(np.asarray(image)[...,3],self.img[...,3])
                self.assertIn("icc_profile",image.info)
        self.assertEqual(len(self.d.project_files(self.key)["exports"]),2)
        self.assertEqual(len(self.d.pipeline(self.key).history()),1)

    def test_export_rejected_on_failed_or_cancelled_check(self):
        opts=dict(mode="cell",cell="review",export_png=True)
        self.plan["steps"]=[dict(op="grade",ev=.1)]
        with patch.object(pp.color_agent,"pixel_digest",return_value="incorrect"):
            job=self.submit(**opts)
        self.assertEqual(job["state"],"failed")
        self.assertFalse(self.d.published(job["run"]))
        stage=self.d.timeline._stage_export
        def cancel(folder,status,*args):
            elapsed=stage(folder,status,*args)
            self.d.timeline.cancel(self.key,status["run"])
            return elapsed
        with patch.object(self.d.timeline,"_stage_export",side_effect=cancel):
            job=self.submit(**opts)
        self.assertEqual(job["state"],"cancelled")
        self.assertFalse(self.d.published(job["run"]))
        self.assertFalse((self.d.store/"exports"/job["run"]).exists())
        self.assertFalse(self.d.project_files(self.key)["exports"])

    def test_smart_scope_is_recomputed_and_intersected(self):
        self.d.region=Mock(return_value=dict(weights=base64.b64encode(np.full_like(self.fx.g,255)).decode()))
        self.plan["steps"]=[dict(op="invert",scope=dict(smart=dict(part="eyes")))]
        for _ in range(2):
            job=self.submit(mode="cell",cell="review")
            self.assertEqual(job["state"],"completed",job)
            self.assertEqual(job["cells"][0]["state"],"completed")
        self.assertEqual(self.d.region.call_count,2)

