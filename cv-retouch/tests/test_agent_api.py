"""No production photos or model downloads."""
import base64
import unittest
from unittest.mock import Mock

import numpy as np
import test_agent_color as fixture
import agent_api as api
import portrait_pipeline as pp
import smart_regions


class Compiler(unittest.TestCase):
    def setUp(self):
        self.refs = {p: dict(selection=c*64, base_id="B", source="automatic")
                     for p, c in zip(api.PARTS, "abcd")}

    def test_ranges(self):
        original = pp.describe()
        for n in (-50, 0, 50):
            plan = api.compile_skin_exposure("B", self.refs, n)
            pp.validate(plan)
            self.assertEqual(plan["protect"], [c*64 for c in "bcd"])
            self.assertEqual(plan["steps"][0]["exposure"], n)
        for n in (-51, 51, True, 0.5):
            with self.assertRaisesRegex(api.OperationError, "invalid_value"):
                api.compile_skin_exposure("B", self.refs, n)
        with self.assertRaisesRegex(api.OperationError, "unsupported_version"):
            api.compile_skin_exposure("B", self.refs, version=2)
        self.assertEqual(pp.describe(), original)

    def test_invalid_refs(self):
        for error, hair in [("stale_base", dict(base_id="C")),
                            ("duplicate_mask", dict(selection="b"*64)),
                            ("invalid_selection", dict(selection="whole")),
                            ("invalid_source", dict(source="guess"))]:
            with self.assertRaisesRegex(api.OperationError, error):
                api.compile_skin_exposure("B", dict(self.refs, hair=self.refs["hair"] | hair))
        del self.refs["hair"]
        with self.assertRaisesRegex(api.OperationError, "missing_mask: hair"):
            api.compile_skin_exposure("B", self.refs)


class Proposal(unittest.TestCase):
    def setUp(self):
        fx = fixture.AgentTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.d, self.key = fx.d, fx.key
        self.addCleanup(self.d.timeline.close)
        flow = self.d.pipeline(self.key)
        self.view = flow.view(flow.read())
        self.grid = np.zeros_like(fx.g)
        self.grid[5:10] = 128
        self.saved = self.d.save_selection(dict(flow.job(self.view), name="manual",
            weights=base64.b64encode(self.grid.tobytes()).decode()))["selection"]
        self.d.region = Mock(side_effect=self.region)

    def region(self, data):
        g = np.zeros_like(self.grid)
        if data["part"] == "face":
            g[:8] = 255
        else:
            g[{"eyes":1, "lips":2, "hair":3}[data["part"]]] = 255
        return dict(weights=base64.b64encode(g.tobytes()).decode(), info={})

    def propose(self, **kwargs):
        return api.propose_masks(self.d, self.key, self.view["revision"], **kwargs)["masks"]

    def test_assisted(self):
        masks = self.propose()
        self.assertTrue(all(m["source"] == "automatic" for m in masks.values()))
        face = self.propose(assist={"face_skin":self.saved})["face_skin"]
        self.assertEqual(face["source"], "assisted")
        self.assertEqual(np.count_nonzero(face["weights"]), 3*1024)
        hair = self.propose(assist={"hair":self.saved})["hair"]
        self.assertEqual(hair["weights"][3,0], 255)
        self.assertEqual(hair["weights"][6,0], 128)
        self.assertEqual(len(self.d.selections(self.key)), 1)

    def test_frozen_labels_and_manual_scope(self):
        frame = object.__new__(smart_regions.Frame)
        frame.ids = np.zeros_like(self.grid)
        frame.ids[:8] = 3
        frame.ids[8:] = 1
        frame.opaque = None
        def features(part):
            g = np.zeros_like(frame.ids)
            g[1 if part == "eyes" else 2] = 255
            return g, {}
        frame.face_parts = features
        self.d.landmark_frame = Mock(return_value=frame)
        del self.d.region
        masks = self.propose(assist={"face_skin": self.saved})
        self.assertEqual(masks["hair"]["info"]["model"], "frozen")
        self.assertEqual(masks["face_skin"]["weights"][6,0], 128)
        self.assertFalse(masks["face_skin"]["weights"][8:].any())
        frame.ids[:] = 3
        with self.assertRaisesRegex(api.OperationError, "detection_failed: hair"):
            self.propose()

    def test_explicit_replacement(self):
        def fail(data):
            if data["part"] == "hair":
                raise ValueError("unavailable")
            return self.region(data)
        self.d.region.side_effect = fail
        with self.assertRaisesRegex(api.OperationError, "detection_failed: hair"):
            self.propose()
        masks = self.propose(replace={"hair":self.saved})
        self.assertEqual(masks["hair"]["source"], "manual")
        with self.assertRaisesRegex(api.OperationError, "conflicting_modes"):
            self.propose(assist={"hair":self.saved}, replace={"hair":self.saved})
        with self.assertRaises(ValueError):
            api.propose_masks(self.d, self.key, -1)

    def test_protection_revision_and_failed_freeze(self):
        blocked = np.zeros_like(self.grid, dtype=bool)
        blocked[5:7, 10:80] = True
        mask = self.d.save_mask(dict(id=self.key, bits=base64.b64encode(np.packbits(blocked)).decode()))
        flow = self.d.pipeline(self.key)
        flow.mutate(dict(id=self.key, revision=0, action="protect", **mask))
        req = dict(id=self.key, revision=1, action="inspect")
        result = api.mask_request(self.d, req)
        weights = np.frombuffer(base64.b64decode(result["weights"]),np.uint8).reshape(1024,1024)
        np.testing.assert_array_equal(weights, blocked.astype(np.uint8)*255)
        with self.assertRaises(ValueError):
            api.mask_request(self.d, dict(req,revision=0))
        frozen = api.mask_request(self.d,dict(req,action="freeze",replace={"face_skin":self.saved}))
        actual = self.d.selection(self.key,frozen["masks"]["face_skin"]["selection"])[1]
        self.assertFalse(actual[blocked].any())
        np.testing.assert_array_equal(self.d.selection(self.key,self.saved)[1],self.grid)
        count = len(self.d.selections(self.key))
        self.d.region.side_effect = ValueError("failed detection")
        with self.assertRaisesRegex(api.OperationError,"detection_failed"):
            api.mask_request(self.d,dict(req,action="freeze"))
        self.assertEqual(len(self.d.selections(self.key)),count)

    def test_http_manual_round_trip(self):
        import json
        from functools import partial
        from threading import Thread
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import agent_skin
        import review_web
        from PIL import Image

        srv = review_web.bind_server(0, False)
        srv.desk = self.d
        self.addCleanup(srv.server_close)
        Thread(target=srv.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(srv.shutdown)
        send = partial(agent_skin.call, srv.server_port)
        meta, grid = agent_skin.read_mask(send, self.key, 0, self.saved)
        self.assertEqual(meta["metadata"]["name"], "manual")
        np.testing.assert_array_equal(grid, self.grid)
        self.assertFalse(agent_skin.read_mask(send, self.key, 0)[1].any())
        self.grid[:] = 0
        self.grid[200:800,600:900] = 128
        flow = self.d.pipeline(self.key)
        edited = self.d.save_selection(dict(flow.job(self.view), name="manual",
            weights=base64.b64encode(self.grid.tobytes()).decode()))["selection"]
        self.assertNotEqual(edited, self.saved)
        img = np.full((96,160,4), 120, np.uint8)
        img[...,3] = 255
        img[40:46,105:115,:3] = 254
        self.d.local_frame.side_effect = lambda *_:(img.copy(), np.full_like(self.grid,255))
        from unittest.mock import patch
        labels = np.full_like(self.grid, 3)
        for name,value in (("metadata", ({},{})), ("load",img),
                           ("frozen", ({},(labels,np.full_like(labels,255))))):
            stub = patch("style_m14."+name,return_value=value)
            stub.start()
            self.addCleanup(stub.stop)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            result = agent_skin.compare(send,self.key,0,folder,{},{"face_skin":edited},[6,12])
            self.assertEqual(result["state"], "review")
            np.testing.assert_array_equal(np.asarray(Image.open(folder/"face_skin.png")),self.grid)
            frozen = json.loads((folder/"frozen.json").read_text())
            self.assertEqual(frozen["masks"]["face_skin"]["manual_id"],edited)
            a,b = result["candidates"]
            self.assertNotEqual(a["metrics"]["pixel_sha256"], b["metrics"]["pixel_sha256"])
            self.assertTrue((folder/"B"/"after-crop.png").is_file())
            self.d.timeline.native.clear()
            replay = agent_skin.render(send,frozen,6,folder/"replay",True)
            self.assertEqual(replay["metrics"]["pixel_sha256"],a["metrics"]["pixel_sha256"])
            self.assertEqual(flow.read()["revision"], 0)
            import hashlib
            import color_agent
            def pixels():
                return hashlib.sha256(color_agent.compose(self.d,flow,flow.view(flow.read()))).hexdigest()
            with self.assertRaises(ValueError):
                send("agent-skin/commit", dict(id=self.key, revision=0, run=a["run"],
                                             origin=a["origin"], pixel_sha256="0"*64))
            self.assertEqual(flow.read()["revision"],0)
            from concurrent.futures import ThreadPoolExecutor
            from threading import Barrier
            gate = Barrier(2)
            def request_commit():
                gate.wait(timeout=10)
                return agent_skin.commit(send,self.key,0,folder/"A")
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(request_commit) for _ in range(2)]
                responses = [f.result(timeout=20) for f in futures]
            self.assertCountEqual([r["status"] for r in responses],["committed","already_committed"])
            self.assertEqual(len(flow.read()["steps"]["layers"]),1)
            saved = responses[0]
            self.assertEqual(saved["revision"],1)
            self.assertEqual(pixels(),a["metrics"]["pixel_sha256"])
            self.assertEqual(agent_skin.commit(send,self.key,0,folder/"A")["status"],"already_committed")
            with self.assertRaisesRegex(ValueError,"stale_base"):
                agent_skin.commit(send,self.key,0,folder/"B")
            flow.mutate(dict(action="undo", revision=1))
            self.assertEqual(pixels(),a["metrics"]["baseline_sha256"])
            flow.mutate(dict(action="redo", revision=2))
            self.assertEqual(pixels(),a["metrics"]["pixel_sha256"])
            params = dict(id=self.key, revision=3, action="edit_skin_exposure", index=0)
            with self.assertRaises(ValueError):
                send("pipeline",dict(params,exposure=51))
            edited = send("pipeline",dict(params,exposure=12))
            self.assertEqual(edited["layers"][0]["selection"],saved["selection"])
            self.assertEqual(pixels(),b["metrics"]["pixel_sha256"])
            with self.assertRaises(ValueError):
                send("pipeline",dict(params,exposure=4))
