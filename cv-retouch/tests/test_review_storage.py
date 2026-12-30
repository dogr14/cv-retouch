"""Persistence contracts at the existing Desk boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import changzhao  # noqa: F401 - Initialize installed legacy imports.
import review_web as web


class ReviewStorageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = "a" * 24
        self.desk = web.Desk(self.root / "a")
        self.desk.items[self.key] = dict(id=self.key, detail=True, name="test.png", sha256="a"*64)
        self.other = web.Desk(self.root / "b")

    def test_order_and_undo_survive_restart(self):
        for choice in ("B", "A", "undo"):
            state = self.desk.vote(dict(id=self.key, choice=choice, A=dict.fromkeys(web.AXES, 25),
                                        B=dict.fromkeys(web.AXES, 75)))
            self.assertEqual(state["preference"]["samples"], int(choice != "undo"))
        restored = web.Desk(self.desk.store).state()
        self.assertEqual([event["choice"] for event in restored["events"]], ["B", "A", "undo"])
        self.assertEqual(restored["preference"]["samples"], 0)
        self.assertEqual(self.other.state()["events"], [])

    def test_newest_first_and_duplicate_rollback(self):
        params = dict.fromkeys(web.LABELS, 25)
        for name in ("Studio", "暖光"):
            self.desk.save_preset(dict(id=self.key, name=name, params=params))
        with self.assertRaisesRegex(ValueError, "预设名已存在"):
            self.desk.save_preset(dict(id=self.key, name="STUDIO", params=params))
        restored = web.Desk(self.desk.store).presets()
        self.assertEqual([row["name"] for row in restored], ["暖光", "Studio"])
        self.assertEqual(restored[1]["params"], params)
        self.assertEqual(self.other.presets(), [])
