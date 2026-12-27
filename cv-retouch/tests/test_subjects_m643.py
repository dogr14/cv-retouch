"""Synthetic subjects in a square 400px preview."""
from importlib.util import module_from_spec, spec_from_file_location
from itertools import permutations
import json
from pathlib import Path
import unittest


spec = spec_from_file_location("subjects", Path(__file__).resolve().parents[1]
                              / "examples/subjects_m643.py")
subjects = module_from_spec(spec)
spec.loader.exec_module(subjects)


def hit(x, score=.9, turn=0, width=100, y=100):
    native = (x, y, width, 100)
    box = native if turn == 0 else (y, 400-x-width, 100, width)
    return dict(turn=turn, native=native, box=box, score=score, scale=.625 if turn else 1.)


class SubjectTests(unittest.TestCase):
    def test_cross_orientation_duplicate_union(self):
        meta = {}
        best, candidates = subjects.choose_subject([hit(10), hit(14, .95, 1)], None, meta)
        self.assertEqual(candidates, [best])
        self.assertEqual(best["turn"], 1)
        self.assertEqual(best["lock_box"], (10,100,104,100))
        self.assertEqual(meta["selection"]["selected"], 1)
        json.dumps(meta, allow_nan=False)

    def test_reproducible_manual_subjects(self):
        original = [hit(190, .96), hit(22), hit(18, .92, 1)]
        expected = None
        for order in permutations(original):
            meta = {}
            automatic, numbered = subjects.choose_subject(order, None, meta)
            self.assertIsNone(automatic)
            self.assertEqual(meta["selection"]["reason"], "ambiguous_faces")
            self.assertEqual([s["id"] for s in numbered], [1,2])
            expected = expected or numbered
            self.assertEqual(numbered, expected)
            for index in (1, 2):
                sample, _ = subjects.choose_subject(order, index, {})
                self.assertEqual(sample, expected[index-1])
        self.assertEqual(expected[0]["native"][0], 18)
        self.assertNotIn("id", original[0])

    def test_no_transitive_merge(self):
        # Each end overlaps the middle but the two ends are too far apart.
        picked, all_hits = subjects.choose_subject([hit(60, .98), hit(35), hit(85)], None, {})
        self.assertIsNone(picked)
        self.assertEqual(len(all_hits), 2)

    def test_fail_closed(self):
        for selection in (False, True, -1, 0, 1.0, "1", 2):
            self.assertIsNone(subjects.choose_subject([hit(80)], selection, {})[0])
        for selection in (None, 1):
            self.assertIsNone(subjects.choose_subject([], selection, {})[0])
            self.assertIsNone(subjects.choose_subject([hit(0,.79)], selection, {})[0])
            self.assertIsNone(subjects.choose_subject([hit(0,width=31)], selection, {})[0])
        with self.assertRaises(ValueError):
            subjects.choose_subject([hit(0,float("nan"))], None, {})
        with self.assertRaises(ValueError):
            subjects.choose_subject([hit(0,width=0)], None, {})
