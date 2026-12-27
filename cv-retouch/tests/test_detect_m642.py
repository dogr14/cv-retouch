import importlib.util
import json
from pathlib import Path
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location(
    "detector", Path(__file__).resolve().parents[1] / "examples/detect_m642.py")
detector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detector)


class DetectorTests(unittest.TestCase):
    def test_box_rotations(self):
        original = np.zeros((150, 230), dtype=np.uint8)
        original[0:70, 135:230] = 1
        for turn in (0, 1, -1, 2):
            y, x = np.nonzero(np.rot90(original, turn))
            box = (x.min(), y.min(), np.ptp(x)+1, np.ptp(y)+1)
            self.assertEqual(detector._native_box(turn, box, original.shape),
                             (135, 0, 95, 70))

    def test_merge_scales(self):
        first = dict(turn=1, score=.9, box=(15, 25, 40, 60), native=(115, 15, 60, 40))
        second = dict(turn=0, score=.84, box=(116, 15, 61, 42), native=(116, 15, 61, 42))
        log = {}
        self.assertEqual(detector._choose_face([second, first], log), (1, 15, 25, 40, 60))
        json.dumps(log, allow_nan=False)
        self.assertEqual(log["hits"], 2)

    def test_no_ambiguous_or_weak_faces(self):
        hit = dict(turn=0, score=.93, box=(15, 25, 40, 60), native=(15, 25, 40, 60))
        for hits, reason in [
            ([], "no_detection"),
            ([hit, dict(hit, native=(100, 200, 40, 60))], "ambiguous_faces"),
            ([dict(hit, score=.73)], "weak_or_small"),
            ([dict(hit, box=(15, 25, 29, 32))], "weak_or_small"),
        ]:
            log = {}
            self.assertIsNone(detector._choose_face(hits, log))
            self.assertEqual(log["reason"], reason)
