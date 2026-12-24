"""Reproducibility, isolation and lifecycle of the headless review queue."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import threading
import time
import unittest

import test_agent_color as fixture
import agent_notebook as nb
import agent_timeline as timeline


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.ctx=fixture.AgentTests()
        self.ctx.setUp()
        self.addCleanup(self.ctx.doCleanups)
        self.d=self.ctx.d
        self.t=self.d.timeline
        self.addCleanup(self.t.close)
        self.key=self.ctx.key
        self.plan=dict(self.ctx.plan,steps=[fixture.curve(),fixture.curve("b")],
                       target=dict(metric="mean_b",delta=16,tolerance=1))
        self.data=dict(action="submit",id=self.key,revision=0,plan=self.plan)
        dispatch=self.d.colors.dispatch

        def render(data):
            if data["action"]=="analyze":
                return dict(report={"fixture":True},files={})
            return dispatch(data)
        self.d.colors.dispatch=render

    def wait(self,run,states=None):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            status=self.t.get(self.key,run)
            if (status["state"] in states if states else status["state"] not in timeline.LIVE):
                return status
            time.sleep(.01)
        self.fail("worker timeout")

    def submit(self,**opts):
        job=self.t.submit({**self.data,**opts})
        return self.wait(job["run"])

    def archived(self,run):
        path=self.d.store/"run-notebooks"/self.key/(run+".ipynb")
        deadline=time.monotonic()+5
        while not path.exists() and time.monotonic()<deadline:
            time.sleep(.01)
        return json.loads(path.read_text(encoding="utf-8"))

    def test_standalone_review(self):
        first=self.submit()
        book=self.archived(first["run"])
        self.assertEqual(book["cells"][0]["cell_type"],"markdown")
        self.assertEqual(book["cells"][2::2],self.t.get(self.key,first["run"],"notebook")["cells"])
        repeat=self.submit()
        self.assertIn("复用缓存",str(self.archived(repeat["run"])))
        self.assertEqual(book,self.archived(first["run"]))

    def test_cache_dependencies_and_immutable_history(self):
        first=self.submit()
        self.assertEqual(first["state"],"completed",first)
        before=self.t.get(self.key,first["run"],"notebook")
        self.assertNotIn("image/png",json.dumps(self.t.get(self.key)))
        self.assertNotIn("owner",json.dumps(before))
        self.assertTrue(all(c["outputs"] for c in before["cells"]))
        repeat=self.submit()
        self.assertTrue(all(r["state"]=="cached" for r in repeat["cells"]))
        self.plan["steps"][1]["opacity"]=.25
        changed=self.submit()
        self.assertEqual([r["state"] for r in changed["cells"]],["cached"]*3+["completed"]*2)
        self.plan["target"]["delta"]=8
        target=self.submit()
        self.assertEqual([r["state"] for r in target["cells"]],["cached"]*4+["completed"])
        self.assertEqual(timeline.Timeline(self.d).get(self.key,first["run"],"notebook"),before)
        self.d.layer_stamp.return_value=(2,)
        self.assertTrue(all(r["state"]=="completed" for r in self.submit()["cells"]))
        self.assertFalse(self.d.colors.drafts)
        self.assertFalse(self.d.selections(self.key))
        self.d.pipeline(self.key).current(0)

    def test_run_name_roundtrip(self):
        job=self.submit(name="调色实验.ipynb")
        self.assertEqual(job["name"],"调色实验.ipynb")
        listed=self.t.get(self.key)
        self.assertEqual(next(r for r in listed if r["run"]==job["run"])["name"],"调色实验.ipynb")
        self.assertEqual(self.archived(job["run"])["metadata"]["run"]["name"],"调色实验.ipynb")
        with self.assertRaises(ValueError):
            self.t.submit(dict(self.data,name="\n"))

    def test_modes_and_project_binding(self):
        job=self.submit(mode="through",cell="step-1")
        self.assertEqual(len(job["cells"]),3)
        with self.assertRaises(ValueError):
            self.t.get(self.key,job["run"],"step-2")
        single=self.submit(mode="cell",cell="step-1")
        self.assertEqual([r["state"] for r in single["cells"]],["completed"])
        rerun=self.submit(mode="from",cell="step-1")
        self.assertEqual([r["state"] for r in rerun["cells"]],["cached"]*2+["completed"]*3)
        self.assertEqual(self.ctx.desk("c").timeline.get(self.key),[])
        book=self.t.get(self.key,job["run"],"book")
        data=dict(action="submit",id=self.key,revision=0,binding=book["metadata"]["changzhao"],cells=nb.sources(book))
        for key in ("recipe","project","revision","id","runtime"):
            bad=deepcopy(data)
            bad["binding"][key]="wrong"
            with self.assertRaises(ValueError):
                self.t.submit(bad)
        for cell in data["cells"]:
            bad=deepcopy(data)
            bad["cells"][data["cells"].index(cell)]["source"]='{"action":"accept"}'
            with self.assertRaises(ValueError):
                self.t.submit(bad)
        with self.assertRaises(ValueError):
            self.t.submit(dict(self.data,revision=1))

    def test_cancel_running_and_queued_discard_results(self):
        entered,release=threading.Event(),threading.Event()
        old=self.d.colors.dispatch

        def block(data):
            entered.set()
            release.wait(5)
            return old(data)
        self.d.colors.dispatch=block
        try:
            a=self.t.submit(self.data)["run"]
            self.assertTrue(entered.wait(3))
            b=self.t.submit(self.data)["run"]
            self.assertEqual(self.t.get(self.key,b)["state"],"queued")
            self.assertEqual(self.t.cancel(self.key,b)["state"],"cancelled")
            self.assertEqual(self.t.cancel(self.key,a)["state"],"stopping")
        finally:
            release.set()
        self.assertEqual(self.wait(a)["state"],"cancelled")
        self.assertEqual(self.wait(b)["state"],"cancelled")
        for run in (a,b):
            self.assertEqual(self.archived(run)["metadata"]["run"]["state"],"cancelled")
        self.assertEqual(self.submit(mode="through",cell="baseline")["cells"][0]["state"],"completed")

    def test_stale_during_queue_fails_without_publish(self):
        with self.d.lock:
            run=self.t.submit(self.data)["run"]
            self.wait(run,{"running"})
            self.d.layer_stamp.return_value=(9,)
        status=self.wait(run)
        self.assertEqual(status["state"],"failed")
        self.assertEqual(self.archived(run)["metadata"]["run"]["error"],status["error"])
        self.assertFalse(any(r.get("ref") for r in status["cells"]))
        self.assertEqual(self.submit(mode="cell",cell="baseline")["state"],"completed")

    def test_interrupted_record_after_restart(self):
        status=self.submit(mode="cell",cell="baseline")
        self.archived(status["run"])
        previous=status["run"]
        status["run"]="a"*32
        status["state"]="running"
        with closing(sqlite3.connect(self.t.db)) as con,con:
            con.execute("INSERT INTO runs SELECT ?,photo,owner,0,1,?,book FROM runs WHERE run=?",
                        (status["run"],json.dumps(status),previous))
        restored=timeline.Timeline(self.d)
        self.assertEqual(self.archived(status["run"])["metadata"]["run"]["state"],"interrupted")
        self.assertEqual(restored.get(self.key,status["run"])["state"],"interrupted")
        self.assertTrue(restored.get(self.key,status["run"],"baseline")["outputs"])

    def test_delete_removes_record_archive_and_unreferenced_evidence(self):
        first=self.submit()
        repeat=self.submit()
        path=self.d.store/"run-notebooks"/self.key/(first["run"]+".ipynb")
        self.assertTrue(path.exists())
        with self.assertRaises(ValueError):
            self.t.delete(self.key,"f"*32)
        self.assertTrue(self.t.delete(self.key,first["run"])["deleted"])
        self.assertFalse(path.exists())
        self.assertNotIn(first["run"],[r["run"] for r in self.t.get(self.key)])
        with self.assertRaises(ValueError):
            self.t.get(self.key,first["run"])
        self.assertTrue(all(c["outputs"] for c in self.t.get(self.key,repeat["run"],"notebook")["cells"]))
        self.assertTrue(self.t.delete(self.key,repeat["run"])["deleted"])
        with closing(sqlite3.connect(self.t.db)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM evidence").fetchone()[0],0)

    def test_delete_rejects_live_run(self):
        entered,release=threading.Event(),threading.Event()
        old=self.d.colors.dispatch

        def block(data):
            entered.set()
            release.wait(5)
            return old(data)
        self.d.colors.dispatch=block
        try:
            run=self.t.submit(self.data)["run"]
            self.assertTrue(entered.wait(3))
            with self.assertRaisesRegex(ValueError,"请先停止"):
                self.t.delete(self.key,run)
        finally:
            release.set()
        self.wait(run)
        self.assertTrue(self.t.delete(self.key,run)["deleted"])

    def test_unreadable_evidence_cannot_be_reported_as_a_cache_hit(self):
        job=self.submit(mode="through",cell="baseline")
        self.archived(job["run"])
        with closing(sqlite3.connect(self.t.db)) as con,con:
            con.execute("UPDATE evidence SET payload=?",(b"broken",))
        with self.assertRaises(ValueError):
            self.t.get(self.key,job["run"],"baseline")
        result=self.submit(mode="through",cell="baseline")
        self.assertEqual(result["state"],"failed")
        self.assertNotIn("ref",result["cells"][0])
