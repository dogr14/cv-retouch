"""Exercise the live workbench router in two disposable workspaces."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from changzhao import workbench as web
import review_http
import review_web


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

    def request(self, path, status=200, method="GET"):
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)) as conn:
            conn.request(method, path)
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
