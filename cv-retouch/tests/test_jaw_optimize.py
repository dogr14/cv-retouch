"""Model-free tests for the M5.3 fixed-reference jaw search."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import test_agent_color
import test_jaw_shadow
import agent_jaw
import jaw_auto
import jaw_detail
import jaw_edit
import jaw_optimize as opt


class JawOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.f=test_jaw_shadow.ShadowTests()
        self.f.setUp()
        self.base=jaw_edit.draft(self.f.frame,self.f.ctx,dict(side="right",width=-2))

    def test_fixed_reference_measures_both_sides_and_rejects_flat_regions(self):
        f=self.f
        for side in ("right","left"):
            base=jaw_edit.draft(f.frame,f.ctx,dict(side=side))
            probes=opt.Probes(f.frame,f.ctx,base)
            self.assertEqual(probes.measure(f.frame)["inward"],0)
            self.assertEqual(probes.measure(np.roll(f.frame,-3,axis=0))["longest"],33)
            self.assertEqual(probes.measure(np.roll(f.frame,3,axis=0))["outward"],33)
            flat=f.frame.copy()
            flat[...,:3]=100
            self.assertFalse(opt.Probes(flat,f.ctx,base).valid.any())
            flat=f.frame.copy()
            flat[...,3]=254
            self.assertFalse(opt.Probes(flat,f.ctx,base).valid.any())

    def test_protected_points_are_not_evidence(self):
        f=self.f
        empty=np.zeros_like(f.labels,np.uint8)
        locked=np.ones_like(empty,bool)
        for key,value in (("manual",empty),("paint",empty),("blocked",locked),
                          ("detail",(f.labels,locked,{}))):
            params=dict(manual=None,paint=None,blocked=None,detail=None)
            params[key]=value
            probes=opt.Probes(f.frame,f.ctx,self.base)
            probes.restrict(f.frame.shape[1::-1],self.base["crop"],f.labels,**params)
            self.assertFalse(probes.valid.any())
            self.assertEqual(list(opt.proposals(self.base,probes)),[self.base])
        decision,winner,prior=opt.search(f.frame,f.labels,f.ctx,self.base,self.base,blocked=locked)
        self.assertIsNone(winner)
        self.assertIsNone(prior)
        self.assertEqual(len(decision["trials"]),1)
        self.assertIsNone(decision["selected"])

    def test_proposals_respect_user_offsets_and_zero_knots(self):
        f=self.f
        probes=opt.Probes(f.frame,f.ctx,self.base)
        probes.start[:]=3.25
        edit=dict(self.base,offset_px=[0,1.3,0,0,0],weights=[1,.8,0,.9,1])
        saved=deepcopy(edit)
        candidates=list(opt.proposals(edit,probes))
        self.assertLessEqual(len(candidates),15)
        self.assertEqual(candidates[0],saved)
        self.assertGreater(len(candidates),3)
        self.assertEqual(len(candidates),len({tuple(c["offset_px"]) for c in candidates}))
        for c in candidates:
            self.assertEqual(c["offset_px"][1:3],[1.3,0])
            self.assertEqual(dict(c,offset_px=saved["offset_px"]),saved)
            jaw_edit.apply(f.ctx,self.base,c)
        self.assertEqual(saved,edit)
        probes.valid[::4]=False
        self.assertEqual(len(list(opt.proposals(edit,probes))),1)

    def test_improvement_requires_continuous_dual_evidence(self):
        baseline=dict(measured=15,inward=6,longest=6,indices=list(range(6)),outward=0)
        row=dict(baseline,inward=8,longest=8,indices=list(range(8)))
        self.assertTrue(opt.improves(row,baseline))
        self.assertTrue(opt.improves(row,None))
        self.assertFalse(opt.improves(dict(row,longest=3),None))
        self.assertFalse(opt.improves(dict(baseline,peak_px=9),baseline))
        for change in (dict(inward=7),dict(outward=1),dict(longest=5),dict(measured=13),
                       dict(indices=list(range(2,10)))):
            self.assertFalse(opt.improves(dict(row,**change),baseline))

    def test_neutral_search_is_stable_and_read_only(self):
        f=self.f
        original=f.frame.copy()
        old_mesh=deepcopy(f.ctx["mesh"]["oval"])
        baseline,_,_=jaw_auto.preview(f.frame,f.labels,f.ctx,"right")
        decision,winner,prior=opt.search(f.frame,f.labels,f.ctx,self.base,self.base)
        self.assertFalse(decision["improved"])
        self.assertEqual(decision["selected"],0)
        self.assertIsNone(prior)
        self.assertEqual(winner[0],self.base)
        np.testing.assert_array_equal(winner[2],baseline)
        np.testing.assert_array_equal(f.frame,original)
        self.assertEqual(f.ctx["mesh"]["oval"],old_mesh)

    def test_search_selection_retains_the_baseline_and_replays(self):
        f=self.f
        candidate=dict(self.base,offset_px=[0,0,-1,0,0])
        # Isolate tie-breaking and image bookkeeping from the synthetic skin profile.
        def score(n):
            return dict(measured=25,inward=n,longest=n,indices=list(range(n)),outward=0)
        with patch.object(opt,"proposals",return_value=[self.base,candidate]), \
             patch.object(opt.Probes,"measure",side_effect=[score(4),score(7)]):
            decision,winner,prior=opt.search(f.frame,f.labels,f.ctx,self.base,self.base)
        self.assertEqual(decision["selected"],1)
        self.assertEqual(winner[0],candidate)
        x,y,u,v=self.base["crop"]
        original,_,_=jaw_auto.preview(f.frame,f.labels,f.ctx,"right")
        np.testing.assert_array_equal(prior,original[y:v,x:u])
        ctx,inf=jaw_edit.apply(f.ctx,self.base,winner[0])
        replay,_,_=jaw_auto.preview(f.frame,f.labels,ctx,"right",influence=inf)
        np.testing.assert_array_equal(winner[2],replay)

    def test_server_checks_binding_runs_parser_once_and_rechecks_revision(self):
        f=self.f
        fixture=test_agent_color.AgentTests()
        fixture.setUp()
        desk=fixture.d
        self.addCleanup(fixture.doCleanups)
        self.addCleanup(desk.timeline.close)
        data=dict(id=fixture.key,side="right",revision=0,optimize=True,parser="zoom6")
        guard=np.zeros_like(f.labels,bool)
        with patch("style_m14.metadata",return_value=({},{})), \
             patch("style_m14.frozen",return_value=(f.ctx,(f.labels,None))), \
             patch("face_guard.for_step",return_value=f.ctx), \
             patch("color_agent.compose",return_value=f.frame), \
             patch.object(jaw_detail,"prepare",return_value=(f.labels,guard,{})) as parser:
            for change in (dict(optimize=1),dict(draft=True),dict(curve=self.base),dict(revision=1)):
                with self.assertRaises(ValueError):
                    agent_jaw.request(desk,dict(data,**change))
            parser.assert_not_called()
            result=agent_jaw.request(desk,data)
            self.assertEqual(parser.call_count,1)
            self.assertGreater(len(result["optimization"]["trials"]),1)
            self.assertEqual(result["state"],"review")
            self.assertNotIn("prior",result["files"])
            self.assertEqual(desk.pipeline(fixture.key).read()["revision"],0)
            self.assertEqual(desk.selections(fixture.key),[])
            def change_version(*args,**kwargs):
                self.assertFalse(desk.lock.locked())
                desk.process_steps(dict(id=fixture.key,revision=0,action="protect",mask=""))
                return opt_search(*args,**kwargs)
            opt_search=opt.search
            locked=dict(result["curve"],offset_px=[.1]*5)
            with patch.object(opt,"search",side_effect=change_version):
                with self.assertRaisesRegex(ValueError,"处理记录已变化"):
                    agent_jaw.request(desk,dict(data,curve=locked))
