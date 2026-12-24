import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/scripts"))
import retouch_job as jobs
import studio
import style_m14


class RetouchJobTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        root = patch.object(jobs, "PROJECTS", self.base / "projects")
        root.start()
        self.addCleanup(root.stop)

    def test_separate_projects_and_final(self):
        one = jobs.create("同图 厚涂")
        two = jobs.create("同图 厚涂")
        self.assertNotEqual(one, two)
        a = jobs.step(one, "眼睛")
        b = jobs.step(one, "眼睛")
        self.assertEqual(b.name, "002-眼睛")
        self.assertEqual(jobs.step(two, "测试").name, "001-测试")
        source = a / "out.png"
        source.write_bytes(b"trial")
        saved = jobs.keep(one, source, "版本A")
        with self.assertRaises(FileExistsError):
            jobs.keep(one, source, "版本A")
        with self.assertRaises(ValueError):
            jobs.keep(two, source)
        (one / "work").rename(one / "archived")
        self.assertEqual(saved.read_bytes(), b"trial")
        self.assertEqual(jobs.step(one, "新一轮").name, "001-新一轮")

    def test_invalid_paths(self):
        job = jobs.create("test")
        for name in ("", "..", "../escape", r"..\escape", "x:y"):
            with self.assertRaises(ValueError):
                jobs.step(job, name)
        with self.assertRaises(ValueError):
            jobs.step(self.base, "outside")

    def test_studio_job_output(self):
        job = jobs.create("单图")
        image = self.base / "source.png"
        Image.new("RGB", (512, 512), (124, 99, 85)).save(image)
        settings = self.base / "settings.json"
        settings.write_text(json.dumps({"plan": {}, "frequency": {}}))
        with patch.object(sys, "argv", ["studio", "--job", str(job), "--input", str(image),
                                       "--settings", str(settings), "--cache", "off"]):
            result = studio.main(studio.args())
        folder = job / "work/001-full/result"
        self.assertEqual(Path(result["out"]), folder)
        self.assertTrue((folder / "recipe.json").exists())
        self.assertTrue((folder / "retouched.png").exists())

    def test_pearl_destination(self):
        job = jobs.create("珠光")
        args = ["style_m14", "apply", "--input", "a.png", "--job", str(job)]
        with patch.object(sys, "argv", args), patch.object(style_m14, "run", return_value={}):
            result = style_m14.main(style_m14.parse())
        self.assertEqual(Path(result["out"]), job / "work/001-pearl-apply/result")
        self.assertTrue(Path(result["out"]).is_dir())
        with patch.object(sys, "argv", args + ["--out", "other"]), self.assertRaises(ValueError):
            style_m14.parse()
