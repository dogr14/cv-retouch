"""Read-only review and the constrained CV notebook interpreter."""
import json
import unittest
from copy import deepcopy
import test_agent_color as fixture
import agent_notebook as nb
import color_agent


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.ctx=fixture.AgentTests()
        self.ctx.setUp()
        self.addCleanup(self.ctx.doCleanups)
        self.plan=dict(self.ctx.plan,target=dict(metric="mean_b",delta=12,tolerance=.01))
        self.d=self.ctx.d

    def send(self,data):
        return nb.dispatch(self.d,dict(data,id=self.ctx.key,revision=0))

    def review(self,**override):
        return self.ctx.call("compare",plan={**self.plan,**override})

    def test_winner_matches_preview_and_keeps_all_owners(self):
        live=[self.ctx.candidate() for _ in range(color_agent.MAX_DRAFTS)]
        result=self.review()
        self.assertTrue(result["winner"])
        self.assertLess(result["best_error"],12)
        self.assertLessEqual(len(result["candidates"]),4)
        best=result["candidates"][result["winner"]-1]
        check=self.ctx.call("simulate",plan=result["winner_plan"])
        self.assertEqual(check["metrics"],best["metrics"])
        self.assertEqual(result["files"][best["evidence"]["after-crop.png"]],check["files"]["after-crop.png"])
        self.assertNotIn("owner",json.dumps(result))
        self.assertEqual(list(self.d.colors.drafts),[d["draft"] for d in live])
        for draft in live:
            self.ctx.call("evaluate",**self.ctx.handle(draft))
        self.assertEqual(self.d.selections(self.ctx.key),[])

    def test_reject_noop_wrong_direction_and_violations(self):
        for result in [self.review(steps=[dict(fixture.curve(),opacity=0)]),
                       self.review(target=dict(metric="mean_b",delta=-5,tolerance=.1)),
                       self.review(scope=dict(whole=True),protect=[],limits=dict(max_skin_changed=0)),
                       self.review(target=dict(metric="mean_b",delta=0,tolerance=0))]:
            self.assertIsNone(result["winner"])
            self.assertIsNone(result["winner_plan"])
        self.assertFalse(self.d.colors.drafts)

    def test_invalid_goal_and_stale_revision(self):
        baseline=self.review(target=dict(metric="mean_b",delta=10,tolerance=10))
        self.assertEqual(baseline["stop"],"baseline_sufficient")
        self.assertEqual(baseline["candidates"],[])
        for target in [{},dict(metric="unknown",delta=4,tolerance=1),
                       dict(metric="mean_r",delta=True,tolerance=0),
                       dict(metric="mean_r",delta=float("nan"),tolerance=1)]:
            with self.assertRaises(ValueError):
                self.review(target=target)
        with self.assertRaises(ValueError):
            self.ctx.call("compare",revision=1,plan=self.plan)

    def test_ordered_prefix_independent_reexecution_and_no_side_effects(self):
        plan=dict(self.plan,steps=[fixture.curve(),fixture.curve("b")])
        book=self.send(dict(action="build",plan=plan))
        result=nb.execute(book,self.send,"step-2")
        outputs=result["cells"][3]["outputs"]
        summary=json.loads(outputs[0]["data"]["text/plain"])
        expected=self.ctx.call("simulate",plan=dict(self.ctx.plan,steps=plan["steps"]))
        self.assertEqual(summary["metrics"],json.loads(json.dumps(expected["metrics"])))
        self.assertEqual(outputs[-1]["data"]["image/png"],expected["files"]["after-crop.png"])
        self.assertTrue(all(not c["outputs"] for c in book["cells"]))
        again=nb.execute(result,self.send,"review")
        self.assertFalse(again["cells"][3]["outputs"])
        self.assertTrue(again["cells"][-1]["outputs"])
        self.assertFalse(self.d.colors.drafts)
        self.assertEqual(self.d.selections(self.ctx.key),[])

    def test_untrusted_notebook(self):
        book=self.send(dict(action="build",plan=self.plan))
        for key in ("id","recipe","project","revision","runtime"):
            bad=deepcopy(book)
            bad["metadata"]["changzhao"][key]="other"
            with self.assertRaises(ValueError):
                nb.execute(bad,self.send,"step-1")
        for source in ('{"action":"accept"}','{"action":"export"}','import os','[]',
                       '{"action":"simulate","limits":{},"step":{"op":"unknown"}}'):
            bad=deepcopy(book)
            bad["cells"][2]["source"]=source
            with self.assertRaises(ValueError):
                nb.execute(bad,self.send,"step-1")
        book["cells"][1]["id"]="baseline"
        with self.assertRaises(ValueError):
            nb.execute(book,self.send,"baseline")
        self.assertFalse(self.d.colors.drafts)
        self.assertEqual(len(self.d.pipeline(self.ctx.key).history()),1)

