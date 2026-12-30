"""Known lighting, geometry and containment controls for M6.6.3."""
import unittest

import numpy as np

from changzhao.portrait import facial_relief as app, relief_m663


class ReliefTests(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((260, 300), dtype='f')
        self.p = np.zeros((68, 2), 'f')
        for i, x in ((36, 100), (42, 200)):
            self.p[i:i+6] = [(x-21, 80), (x-9, 75), (x+9, 75),
                             (x+21, 80), (x+9, 85), (x-9, 85)]
        self.p[8] = (150, 225)
        self.p[31], self.p[35] = (130, 135), (170, 135)
        self.p[48], self.p[54] = (118, 180), (182, 180)
        self.w = np.ones_like(self.y)
        self.edge, self.spots = np.zeros_like(self.w), np.zeros_like(self.w)
        self.flat = np.full((*self.y.shape, 3), (180, 151, 132), 'uint8')
        self.hollow = np.exp(-((self.x-100)**2/350+(self.y-107)**2/72))
        self.fold = np.exp(-((self.x-111)**2/65+(self.y-155)**2/280))
        self.rgb = self.flat-np.rint(12*(self.hollow+self.fold))[..., None].astype('uint8')

    def test_frozen_import_matches_public_interface(self):
        self.assertIs(app.guides, relief_m663.guides)
        self.assertEqual(app.STRENGTHS, relief_m663.STRENGTHS)
        for region in ("eyes", "folds", "both"):
            frozen = relief_m663.relief(self.rgb, self.rgb, self.w, self.p, 100,
                                        self.edge, self.spots, region)[0]
            np.testing.assert_array_equal(self.plan(region), frozen)

    def plan(self, region='both', original=None):
        return app.relief(self.rgb if original is None else original, self.rgb, self.w,
                          self.p, 100, self.edge, self.spots, region)[0]

    def test_both_hollows_and_preserved_roll_crease_and_lips(self):
        a = self.plan()
        self.assertGreater(a[107, 100], 4)
        self.assertGreater(a[155, 111], 3)
        self.assertFalse(a[:96].any())
        self.assertFalse(a[155, 122:128].any())
        self.assertEqual(a[180, 118], 0)
        self.assertFalse(a[:, 150:].any())
        self.assertLessEqual(a.max(), 7)
        last = np.zeros_like(a)
        for s in app.STRENGTHS.values():
            current = np.rint(a*s)
            self.assertTrue((current >= last).all())
            last = current

    def test_independent_controls_and_replay(self):
        eyes, folds = self.plan('eyes'), self.plan('folds')
        self.assertFalse(eyes[155, 111])
        self.assertFalse(folds[107, 100])
        np.testing.assert_array_equal(eyes+folds, self.plan())
        np.testing.assert_array_equal(self.plan(), self.plan())
        with self.assertRaises(ValueError):
            self.plan('nose')

    def test_directional_light_and_partial_mask(self):
        self.w[0:90, 50:155] = 0
        self.rgb = self.flat + np.rint(.12*self.x-.075*self.y)[..., None].astype('int16')
        self.rgb = self.rgb.astype('uint8')
        self.assertFalse(np.rint(self.plan()).any())

    def test_locks_and_strong_edges(self):
        self.w[100:110, 87:95] = 0
        self.edge[152:160, 110:115] = 1
        self.spots[107, 100] = .1
        before = self.plan()
        self.rgb[self.w == 0] = [255, 0, 180]
        after = self.plan()
        self.assertFalse(after[self.w == 0].any())
        self.assertEqual(after[155, 111], 0)
        self.assertEqual(after[107, 100], 0)
        np.testing.assert_array_equal(before, after)
        self.rgb[:, 104] = [15, 10, 8]
        self.assertFalse(self.plan()[:, 103:106].any())

    def test_deep_shadow_and_bright_ridge(self):
        self.rgb = self.flat-np.rint(85*self.hollow)[..., None].astype('uint8')
        self.assertEqual(self.plan()[107, 100], 0)
        self.rgb = self.flat+np.rint(20*self.hollow)[..., None].astype('uint8')
        self.assertEqual(self.plan()[107, 100], 0)

    def test_colored_makeup_and_empty_support(self):
        self.assertGreater(self.plan()[107, 100], 3)
        # Muted red paint with almost the same luminance as the hollow.
        self.rgb[100:114, 91:110] = [196, 126, 115]
        self.assertFalse(self.plan()[100:114, 91:110].any())
        self.w.fill(0)
        self.assertFalse(self.plan().any())

    def test_rotation_equivariance(self):
        before = self.plan()
        old_width = self.rgb.shape[1]
        self.rgb, self.edge, self.spots, self.w = map(np.rot90, (self.rgb, self.edge, self.spots, self.w))
        self.p = np.stack((self.p[:, 1], old_width-1-self.p[:, 0]), axis=1)
        np.testing.assert_allclose(np.rot90(before), self.plan(), atol=.002)

    def test_alpha_budget_and_invalid_pose(self):
        alpha = np.full(self.w.shape, 255, 'uint8')
        alpha[107, 100] = 96
        self.rgb = np.dstack((self.rgb, alpha))
        original = self.rgb.copy()
        original[..., :3] -= 13
        self.assertLessEqual(self.plan(original=original).max(), 1)
        self.assertEqual(self.plan()[107, 100], 0)
        self.p[8] = (150, 20)
        self.assertFalse(self.plan().any())
        self.p[0] = np.nan
        with self.assertRaises(ValueError):
            self.plan()
