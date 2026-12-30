"""Tests for support, precision and neck-reference validation."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location(
    'audit_m666', Path(__file__).resolve().parents[1]/'examples/audit_m666.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
api = {'__name__': 'unit'}
exec(audit.batch.assemble(), api)


class FinishTests(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((280, 240), dtype='f')
        self.base = np.full((*self.x.shape, 3), (173, 147, 132), dtype='uint8')
        self.p = np.zeros((68, 2), 'f')
        self.p[36:42], self.p[42:48] = (80, 72), (160, 72)
        self.p[8] = (120, 200)
        self.w = (np.hypot((self.x-120)/84, (self.y-112)/74) < 1).astype('f')
        self.edge = np.zeros_like(self.w)
        self.spots = self.edge.copy()
        self.reserved = np.zeros_like(self.w, bool)
        self.other = np.zeros_like(self.w, bool)
        self.scores = np.ones((*self.w.shape, 2), 'f')
        self.target = np.zeros(2, 'f')

    def plan(self, base, original=None):
        y, support, prev = api['skin666'](base if original is None else original, base, self.w,
                                            self.edge, self.spots, self.reserved)
        return api['finish666'](base, y, support, prev, 80., self.target)[0]

    def neck(self, image=None):
        return api['neck_mask666'](self.base if image is None else image,
                                   self.p, 80., self.other, self.scores)

    def test_flat_and_exposure_shoulders(self):
        def strength(value):
            return self.plan(np.full_like(self.base, value))[112, 120, 0]
        self.assertGreater(strength(154), 3.)
        self.assertLess(strength(94), strength(154))
        self.assertLess(strength(218), strength(154))
        self.assertEqual(strength(240), 0.)
        self.assertEqual(strength(32), 0.)

    def test_directional_lighting_and_rotation(self):
        rgb = (self.base+np.rint(.29*(self.x-120))[..., None]).astype('uint8')
        plan = self.plan(rgb)
        self.assertGreater(plan[112, 158, 0], plan[112, 82, 0])
        self.w = np.rot90(self.w)
        self.edge, self.spots, self.reserved = map(np.rot90, (self.edge, self.spots, self.reserved))
        np.testing.assert_allclose(np.rot90(plan), self.plan(np.rot90(rgb)), atol=2e-4)

    def test_guard_values_do_not_affect_lift(self):
        self.w[84:98, 56:95] = 0
        self.reserved[134:150] = True
        self.edge[:, 120:132] = 1
        self.spots[60:68, 146:159] = .2
        lock = (self.w == 0) | self.reserved | (self.edge > 0) | (self.spots > 0)
        before = self.plan(self.base)
        self.base[lock] = (226, 40, 255)
        after = self.plan(self.base)
        self.assertFalse(after[lock].any())
        self.assertTrue(after.any())
        np.testing.assert_array_equal(before, after)

    def test_makeup_hair_and_transparency(self):
        rgba = np.dstack((self.base, np.full(self.w.shape, 255, 'uint8')))
        rgba[:, :85, 3] = 254
        rgba[:, 150:165, :3] = (211, 121, 130)
        rgba[:, 134, :3] = (9, 11, 13)
        field = self.plan(rgba)
        self.assertTrue(field.any())
        self.assertFalse(field[:, :85].any())
        self.assertFalse(field[:, 150:165].any())
        self.assertFalse(field[:, 134].any())

    def test_height_and_width_of_neck_support(self):
        self.assertGreater(self.neck().sum(), 500)
        self.scores[..., 1] = .80
        self.assertFalse(self.neck().any())
        self.scores[:, 118:123, 1] = 1.
        self.assertFalse(self.neck().any())
        self.scores[...] = 1.
        self.other[200:] = True
        self.assertFalse(self.neck().any())
        self.other.fill(False)
        self.assertFalse(self.neck(np.dstack((self.base, self.other.astype('uint8')))).any())

    def test_rolled_neck_geometry(self):
        angle = .44
        delta = self.p-self.p[8]
        self.p += delta@np.array([[np.cos(angle)-1, np.sin(angle)],
                                 [-np.sin(angle), np.cos(angle)-1]])
        zone = self.neck()
        self.assertTrue(zone[233, 105])
        self.assertFalse(zone[235, 164])
        self.assertFalse(zone[:200].any())

    def test_skip_unreliable_neck_or_small_difference(self):
        match = api['neck_match666']
        skin = self.base[:10, :20].reshape(-1, 3)
        for other, reason in [(skin[:10], 'insufficient_skin'), (skin-60, 'different_light'),
                              (skin-30, 'no_overlap'), (skin, 'already_close'),
                              (skin+[19, -4, 0], 'mixed_color')]:
            target, meta = match(skin, other, 80)
            self.assertEqual(meta['reason'], reason)
            self.assertFalse(target.any())

    def test_tint_reduces_difference_only_on_face(self):
        skin = self.base[:10, :20].reshape(-1, 3)
        neck = skin+[8, 0, -7]
        self.target, info = api['neck_match666'](skin, neck, 80)
        self.assertEqual(info['reason'], 'matched')
        plan = self.plan(self.base)
        delta = api['steps666'](plan, 1.)
        self.assertFalse(delta[self.neck()].any())
        self.assertTrue((delta[112, 120, :-1] > delta[112, 120, 1:]).all())
        self.target[:] = 0
        self.assertFalse(np.diff(api['steps666'](self.plan(self.base), 1.), axis=2).any())

    def test_strengths_headroom_texture_and_limits(self):
        texture = np.where((self.x+self.y)%2, 2, -2).astype('i2')
        orig = (self.base.astype('i2')+texture[..., None]).astype('uint8')
        rgb = orig+(self.w[..., None]*9).astype('uint8')
        plan = self.plan(rgb, orig)
        last = np.zeros(self.w.shape)
        for level in (.38, .70, 1.):
            delta = api['steps666'](plan, level)
            self.assertLessEqual(delta.max()+9, 14)
            self.assertGreaterEqual(delta.min(), 0)
            self.assertTrue((delta[..., 1] >= last).all())
            last = delta[..., 1]
            self.assertEqual(delta[112, 120, 0], delta[112, 121, 0])
        self.assertTrue(last.any())

    def test_invalid_plan_and_evidence(self):
        self.w.fill(0)
        self.assertFalse(self.plan(self.base).any())
        self.w[1, 1] = np.nan
        with self.assertRaises(ValueError):
            self.plan(self.base)
        self.scores[2, 3, 0] = 1.05
        with self.assertRaises(ValueError):
            self.neck()
        with self.assertRaises(ValueError):
            api['steps666'](np.full((3, 4, 3), 11.), .7)
        with self.assertRaises(ValueError):
            api['frame666'](self.p, 120)

    def test_pixel_audit_rejects_tampering(self):
        plan = self.plan(self.base)
        rgb = (self.base+api['steps666'](plan, .7)).astype('uint8')
        def check(image):
            return audit.check_pixels(self.base, image, self.base, np.s_[:, :], plan,
                                      self.w, .7, np.zeros_like(plan))
        self.assertGreater(check(rgb)[0]['changed'], 0)
        for y, x in ((1, 1), (112, 120)):
            altered = rgb.copy()
            altered[y, x, 0] += 1
            with self.assertRaises(ValueError):
                check(altered)


if __name__ == '__main__':
    unittest.main()
