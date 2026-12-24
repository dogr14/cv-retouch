"""No destructive test may target the checkout's local directory."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import changzhao as cz
from changzhao import maintenance as m

ENV = "env/.venv/Lib/pkg/"
PYC = ENV + "__pycache__/demo.cpython-312.pyc"
NPZ = "cache/" + "a"*64 + "/sam-" + "b"*64 + ".npz"
EDGE = "checks/m15/edge-test/"


class CleanupTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "local"
        self.root.mkdir()
        scope = patch.object(m, "LOCAL", self.root)
        scope.start()
        self.addCleanup(scope.stop)
        self.put(ENV+"demo.py")
        self.put(EDGE+"Local State")
        self.put(PYC)
        self.put(NPZ)
        self.put(EDGE+"Default/Cache/Cache_Data/index")

    def put(self, name, data="abc"):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf8")
        return path

    def test_default_preview_and_scope(self):
        self.assertIn("cleanup", cz.tools())
        self.assertIn("confirm", cz.describe("cleanup")["signature"])
        keep = ["inputs/raw.png", "projects/job/work/trace.py", "projects/job/final/test.png",
                "processed/review-local/reviews.sqlite", "models/sd-turbo/x", "cache/unknown.npz",
                "cache/developed/a.tif", "checks/desk.cvproj", "checks/m44-reader/a.pyc",
                ENV+"__pycache__/orphan.cpython-312.pyc", EDGE+"Default/Preferences",
                EDGE+"Default/Cache/Cache_Data/notes.txt", "checks/m15/edge-1/ShaderCache/index"]
        for rel in keep:
            self.put(rel)
        before = sorted(self.root.rglob("*"))
        r = cz.cleanup(details=True)
        self.assertTrue(r["dry_run"])
        self.assertEqual(sorted(self.root.rglob("*")), before)
        self.assertEqual(r["candidate_files"], 3)
        self.assertEqual(r["candidate_bytes"], 9)
        self.assertEqual(r["token"], cz.cleanup()["token"])
        json.dumps(r)
        result = cz.cleanup(confirm=r["token"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["removed_files"], 3)
        self.assertEqual(result["removed_bytes"], 9)
        self.assertTrue(all((self.root/p).read_text()=="abc" for p in keep))
        self.assertIsNone(cz.cleanup()["token"])

    def test_group_mismatch_and_bad_token(self):
        for groups in ([], ["inputs"], "**", ["bytecode", "../"]):
            with self.assertRaises(ValueError):
                cz.cleanup(groups)
        token = cz.cleanup("inference")["token"]
        for invalid in ("", True, "yes", token):
            with self.assertRaises(ValueError):
                cz.cleanup(confirm=invalid)
        self.assertTrue((self.root/NPZ).exists())
        result = cz.cleanup(["inference"], confirm=token)
        self.assertEqual(result["removed_files"], 1)
        self.assertFalse((self.root/NPZ).exists())
        self.assertTrue((self.root/PYC).exists())

    def test_changed_before_confirmation_deletes_nothing(self):
        token = cz.cleanup()["token"]
        self.put(PYC, "updated")
        with self.assertRaises(ValueError):
            cz.cleanup(confirm=token)
        self.assertEqual(cz.cleanup()["candidate_files"], 3)
        token = cz.cleanup()["token"]
        (self.root/(ENV+"demo.py")).unlink()
        with self.assertRaises(ValueError):
            cz.cleanup(confirm=token)
        self.assertTrue((self.root/PYC).exists())

    def test_protected_dependency_and_repeat(self):
        for n in ("001-a","002-b"):
            folder = "projects/demo/work/" + n
            self.put(folder+"/round.json", json.dumps({"format": "changzhao-round/1",
                        "source": str(self.root/NPZ), "args": []}))
            self.put(folder+"/result/portrait.png")
        r = cz.cleanup(details=True)
        self.assertNotIn(NPZ, r["candidates"])
        self.assertEqual(len(r["repeated_rounds"]), 1)
        self.assertEqual(r["repeated_rounds"][0]["bytes"], 3)
        cz.cleanup(confirm=r["token"])
        self.assertTrue((self.root/NPZ).exists())
        self.assertEqual(len(list(self.root.rglob("portrait.png"))), 2)

    def test_broken_record_blocks_confirmation(self):
        token = cz.cleanup()["token"]
        self.put("projects/demo/work/001/round.json", "{")
        r = cz.cleanup()
        self.assertIsNone(r["token"])
        self.assertTrue(r["errors"])
        with self.assertRaises(ValueError):
            cz.cleanup(confirm=token)
        self.assertTrue((self.root/PYC).exists())

    def test_hardlink_and_redirect(self):
        os.link(self.root/NPZ, self.root/"other")
        self.assertNotIn(NPZ, cz.cleanup(details=True)["candidates"])
        # Simulate a Windows junction without needing symlink privileges.
        real = Path.lstat
        def stat_with_link(path):
            if path == self.root/"env":
                from types import SimpleNamespace
                return SimpleNamespace(st_mode=real(path).st_mode, st_file_attributes=1024)
            return real(path)
        stamp = m._check_file(self.root, PYC)
        with patch.object(Path, "lstat", stat_with_link), self.assertRaises(ValueError):
            m._remove(self.root, PYC, stamp)
        self.assertTrue((self.root/PYC).exists())

    def test_locked_file_reported(self):
        r = cz.cleanup()
        real = Path.unlink
        def busy(path):
            if path == self.root/NPZ:
                raise PermissionError("in use")
            return real(path)
        with patch.object(Path, "unlink", busy):
            result = cz.cleanup(confirm=r["token"])
        self.assertEqual(result["removed_files"], 2)
        self.assertEqual(result["removed_bytes"], 6)
        self.assertEqual(len(result["errors"]), 1)
        self.assertTrue((self.root/NPZ).exists())
