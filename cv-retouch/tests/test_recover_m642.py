import importlib.util
import unittest
from pathlib import Path
import numpy as np

spec = importlib.util.spec_from_file_location(
    'recover', Path(__file__).resolve().parents[1]/'examples/recover_m642.py')
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class RecoveryTests(unittest.TestCase):
    def test_native_box(self):
        image = np.arange(11*19).reshape(11,19)
        for turn in (0, 1, -1, 2):
            upright = np.rot90(image, turn)
            h,w = upright.shape
            for box in [(0,0,w,h), (1,3,w-2,h-1), (0,5,3,6)]:
                x,y,r,b = box
                a,c,e,g = worker.native_box(image.shape, turn, box)
                np.testing.assert_array_equal(image[c:g,a:e], np.rot90(upright[y:b,x:r], -turn))

    def test_agreement(self):
        f = np.full((68,2), 50.)
        def valid(x, y, span=36):
            f[30] = x,y
            return worker.supported_face(f, np.array([32,35]), np.array([68,35]), span,
                                         (0,0,100,100))
        self.assertTrue(valid(50,55))
        self.assertFalse(valid(90,55))
        self.assertFalse(valid(50,32))
        self.assertFalse(valid(50,55,10))

    def test_dual_parse_veto(self):
        from unittest.mock import patch
        image = np.full((300, 320, 3), 150, np.uint8)
        # Detection centre (150, 150) is (140, 140) in the larger crop.
        f = np.full((68, 2), 140.)
        pose = ((f, np.array([122., 125.]), np.array([158., 125.]), 36.),
                {'score': .9}, True)
        labels = ['face_skin', 'hair', 'clothes', 'background', 'accessories']
        scores = np.zeros((16,16,5), np.float32)
        scores[...,0] = 1
        hair = np.zeros_like(scores)
        hair[...,1] = 1

        def weights(roi, points, d, skin, foreign, side, meta):
            self.assertEqual(float(foreign.min()), 1.)
            self.assertEqual(float(skin.max()), 0.)
            return skin > .72, skin

        with patch.object(worker, 'detect_face', return_value=(0,100,100,100,100), create=True), \
                patch.object(worker.cz, 'load', return_value=image), \
                patch.object(worker, '_pose_read', return_value=pose, create=True), \
                patch.object(worker, 'skin_weights', side_effect=weights, create=True), \
                patch.object(worker.cz, 'segment', side_effect=[(scores,labels,{}),(hair,labels,{})]):
            meta = {}
            self.assertIsNone(worker.recover('synthetic', image, meta))
            self.assertEqual(meta['retry_reason'], 'insufficient_consensus')
