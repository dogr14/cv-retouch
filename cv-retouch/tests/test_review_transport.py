"""Exercise the live workbench router in two disposable workspaces."""
import base64
from contextlib import closing
from io import BytesIO
from http.client import HTTPConnection
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from PIL import Image

from changzhao import workbench as web
import review_http
import review_web
from synthetic_portrait import synthetic_inference


class TransportTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.key = "e" * 32
        self.server = web.bind_server(0, False)
        self.addCleanup(self.server.server_close)
        self.assertIs(self.server.RequestHandlerClass, review_http.Handler)
        self.assertIs(web.Handler, review_http.Handler)
        self.assertIs(web.Handler, review_web.Handler)
        self.assertIs(web.Desk, review_web.Desk)
        self.server.desk = web.Desk(root / "first")
        self.server.projects[self.key] = web.Desk(root / "second", project=self.key, name="第二工程")
        thread = Thread(target=self.server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, status=200, method="GET", body=None, headers=None):
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)) as conn:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            payload = response.read()
            self.assertEqual(response.status, status)
            self.assertEqual(response.getheader("Content-Type"), "application/json; charset=utf-8")
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(int(response.getheader("Content-Length")), len(payload))
            return json.loads(payload)

    def test_workspace_scope_and_missing_project(self):
        self.assertEqual(self.request("/api/state")["project"]["id"], "default")
        scoped = self.request(f"/p/{self.key}/api/state")
        self.assertEqual(scoped["project"], {"id": self.key, "name": "第二工程"})
        missing = self.request("/p/" + "c" * 32 + "/api/state", 404)
        self.assertIn("error", missing)
        self.assertEqual(self.request("/api/state")["project"]["id"], "default")

    def test_unmarked_write_keeps_state(self):
        before = self.request("/api/state")
        self.assertEqual(self.request("/api/portrait", 403, "POST"), {})
        self.assertEqual(before, self.request("/api/state"))

    def post(self, path, data, status=200):
        return self.request(f"/p/{self.key}/api/{path}", status, "POST",
                            json.dumps(data).encode(), {"X-Desk": "1"})

    def test_import_preview_selection_and_reopen(self):
        folder = self.server.projects[self.key].store
        prefix = f"/p/{self.key}"
        image = BytesIO()
        Image.new("RGB", (640, 480), (218, 172, 155)).save(image, format="PNG")
        source = image.getvalue()

        def upload(name):
            return self.request(prefix + "/api/portrait/import", 200, "POST", source,
                                {"X-Desk": "1", "X-Name": name})

        with patch.object(review_web.m13, "infer", side_effect=synthetic_inference) as infer:
            first = upload("first.png")
            second = upload("same.png")
            infer.assert_called_once()
        key = first["id"]
        self.assertEqual(second["id"], key)
        item, = second["state"]["items"]
        self.assertEqual(item["name"], "first.png")
        self.assertEqual(self.request("/api/state")["items"], [])
        self.assertEqual(self.post("portrait", dict(action="state", id=key))["revision"], -1)

        preview = self.post("preview", dict(id=key, base=item["base"]))
        with Image.open(BytesIO(base64.b64decode(preview["full"]))) as decoded:
            decoded.load()
            self.assertEqual((decoded.size, decoded.format), ((640, 480), "JPEG"))
        bits = base64.b64encode(bytes([128]) + bytes(131071)).decode()
        mask = self.post("mask", dict(id=key, bits=bits))["mask"]
        self.assertEqual(self.request(f"{prefix}/mask/{key}/{mask}")["bits"], bits)
        protected = dict(name="局部", id=key, mask=mask, params=item["params"],
                         weights=base64.b64encode(bytes([255]) + bytes(1048575)).decode())
        self.assertIn("全部受到保护", self.post("selections", protected, 400)["error"])
        self.assertEqual(self.request(f"{prefix}/api/selections/{key}"), [])
        valid = dict(protected, weights=base64.b64encode(bytes([0, 200]) + bytes(1048574)).decode())
        rev = self.post("selections", valid)["selection"]
        self.assertEqual(self.post("selections", valid)["selection"], rev)
        self.assertEqual(self.request(f"/api/selections/{key}", 404), {})
        reopened = web.Desk(folder, project=self.key)
        reopened.boot()
        self.assertEqual(reopened.paths[key][0].read_bytes(), source)
        self.server.projects[self.key].proofs.close()
        self.server.projects[self.key] = reopened
        saved, = self.request(f"{prefix}/api/selections/{key}")
        self.assertEqual(saved["selection"], rev)
        result = self.request(f"{prefix}/api/selections/{key}/{rev}")
        self.assertEqual((result["weights"], result["mask"]), (valid["weights"], mask))
        self.assertIn("error", self.request(f"{prefix}/api/selections/{key}/" + "f"*64, 400))

    def test_locked_workspace_returns_json_then_recovers(self):
        desk = self.server.projects[self.key]
        desk.reviews.add_preset("first", "初始预设", {"blush": 5}, "2026-01-01")
        key = "b" * 24
        desk.items[key] = dict(id=key, detail=True)
        preset = dict(id=key, name="重试", params=dict.fromkeys(review_web.LABELS, 30))
        prefix = f"/p/{self.key}/api/"
        before = self.request(prefix + "presets")
        connect = sqlite3.connect

        def quick_timeout(database, *args, **kwargs):
            kwargs["timeout"] = .05
            return connect(database, *args, **kwargs)

        with closing(connect(desk.db)) as writer, patch.object(sqlite3, "connect", quick_timeout):
            writer.execute("BEGIN EXCLUSIVE")
            for route in ("state", "presets"):
                result = self.request(prefix + route, 503)
                self.assertEqual(set(result), {"error"})
                self.assertNotIn(str(desk.store), result["error"])
                self.assertNotIn("sqlite", result["error"].lower())
            self.assertIn("error", self.post("presets", preset, 503))
            self.assertEqual(self.request("/api/presets"), [])
            writer.rollback()
        self.assertEqual(self.request(prefix + "presets"), before)
        self.assertEqual(self.request(prefix + "state")["project"]["id"], self.key)
        self.assertEqual(self.post("presets", preset)["name"], "重试")
        self.assertIn("预设名已存在", self.post("presets", preset, 400)["error"])
        self.assertEqual(len(self.request(prefix + "presets")), 2)

    def test_busy_project_index_is_distinct_from_missing_project(self):
        with patch.object(self.server, "open_project", side_effect=sqlite3.OperationalError("private")):
            message = self.request("/p/" + "a"*32 + "/api/state", 500)
            self.assertNotIn("private", message["error"])
        self.request("/p/" + "a"*32 + "/api/state", 404)

    def test_unreadable_history_is_not_returned_as_empty(self):
        desk = self.server.projects[self.key]
        with closing(sqlite3.connect(desk.db)) as con, con:
            con.execute("INSERT INTO events(payload) VALUES(?)", ("{invalid",))
        result = self.request(f"/p/{self.key}/api/state", 500)
        self.assertEqual(set(result), {"error"})
        with closing(sqlite3.connect(desk.db)) as con:
            self.assertEqual(con.execute("SELECT payload FROM events").fetchall(), [("{invalid",)])

    def test_failed_vote_preserves_earlier_event_before_retry(self):
        desk = self.server.projects[self.key]
        key = "c" * 24
        desk.items[key] = dict(id=key, name="sample", sha256="c"*64, detail=True)
        vote = dict(id=key, choice="A", A=dict.fromkeys(review_web.AXES, 10),
                    B=dict.fromkeys(review_web.AXES, 70))
        before = self.post("vote", vote)["events"]
        with closing(sqlite3.connect(desk.db)) as con, con:
            con.execute("""CREATE TRIGGER fail_vote AFTER INSERT ON events
                           BEGIN SELECT RAISE(ABORT, 'temporary failure'); END""")
        self.assertIn("error", self.post("vote", dict(vote, choice="B"), 500))
        self.assertEqual(desk.reviews.events(), before)
        with closing(sqlite3.connect(desk.db)) as con, con:
            con.execute("DROP TRIGGER fail_vote")
        state = self.post("vote", dict(vote, choice="B"))
        self.assertEqual([event["choice"] for event in state["events"]], ["A", "B"])
        self.assertEqual(state["preference"]["samples"], 1)
