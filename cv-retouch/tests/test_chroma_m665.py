"""Color specificity, input validation, trial assembly and native pixel checks."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np


spec = importlib.util.spec_from_file_location(
    'audit_m665', Path(__file__).resolve().parents[1]/'examples/audit_m665.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
api = {'__name__': 'unit'}
exec(audit.batch.assemble(), api)


class ChromaTests(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((155, 200), dtype='f')
        self.base = np.full((155, 200, 3), [181, 148, 126], 'uint8')
        self.w = np.ones(self.x.shape, 'f')
        self.edge = np.zeros_like(self.w)
        self.spots = self.edge.copy()
        self.reserved = np.zeros_like(self.w, bool)
        self.photo = self.base.copy()
        self.photo[..., 0] += self.bump(60, 12)
        self.photo[..., 2] -= self.bump(140, 11)

    def bump(self, x, height, radius=3.1):
        return np.rint(height*np.exp(-((self.x-x)**2+(self.y-74)**2)/(2*radius**2))).astype('uint8')

    def plan(self, image, d=100, original=None):
        return api['chroma665'](image if original is None else original, image, self.w,
                                self.edge, self.spots, self.reserved, d)[0]

    def test_two_casts_preserve_other_opponent_difference(self):
        plan = self.plan(self.photo)
        self.assertGreater(plan[74, 60, 0], 3)
        self.assertGreater(plan[74, 140, 1], 2)
        self.assertFalse(plan[:, :100, 1].any())
        self.assertFalse(plan[:, 100:, 0].any())
        self.assertFalse(plan[:48].any())

    def test_flat_color_linear_gradients_and_large_blush(self):
        for color in [[91, 63, 44], [207, 186, 168], [187, 137, 139]]:
            self.assertFalse(self.plan(np.full_like(self.base, color)).any())
        for direction in (1, -1):
            im = self.base.copy()
            im[..., 0] += np.rint(self.x[:, ::direction]*.17).astype('uint8')
            im[..., 2] -= np.rint(self.y*.1).astype('uint8')
            self.assertFalse(api['shift665'](self.plan(im), 1.).any())
        self.base[..., 0] += self.bump(90, 12, 27)
        self.assertFalse(api['shift665'](self.plan(self.base), 1.).any())

    def test_protected_colors_do_not_leak(self):
        self.w[:, 63:67] = 0
        self.reserved[76:79, :] = True
        self.edge[:, 132:135] = 1
        self.spots[66:68, :] = 1
        lock = (self.w == 0) | (self.spots > 0) | self.reserved | (self.edge > 0)
        original = self.plan(self.photo)
        changed = self.photo.copy()
        changed[lock] = (255, 0, 36)
        self.assertFalse(original[lock].any())
        self.assertTrue(original.any())
        np.testing.assert_array_equal(self.plan(changed), original)

    def test_alpha_and_headroom(self):
        a = np.dstack((self.photo, np.full_like(self.x, 255, dtype='uint8')))
        a[:, :100, 3] = 254
        plan = self.plan(a)
        self.assertFalse(plan[:, :100].any())
        self.assertGreater(plan[:, 100:].max(), 2.)
        a[:, :100, 3] = 255
        for value in (16, 242):
            a[:, :100, :3] = value
            self.assertFalse(self.plan(a)[:, :95].any())
        base = self.photo+9
        self.assertFalse(self.plan(base, original=self.photo).any())

    def test_gloss_makeup_noise_and_mixed_light(self):
        a = self.base.copy()
        a[74, 60, 0] += 17
        a[69:79, 136:144, 0] += 65
        a[70:78, 95:105, :] = 253
        self.assertFalse(api['shift665'](self.plan(a), 1.).any())
        b = self.base.copy()
        b[:, 100:, 0] += 12
        b[:, 100:, 2] -= 8
        self.assertFalse(api['shift665'](self.plan(b), 1.).any())
        lit = self.photo.copy()
        lit[:, 61:] += 44
        self.assertFalse(self.plan(lit)[:, 59:63].any())

    def test_small_face_rotation_texture_and_empty_support(self):
        texture = np.where((self.x+self.y)%2, 1, -1).astype('i2')
        a = (self.photo.astype('i2')+texture[..., None]).astype('uint8')
        plan = self.plan(a, 47)
        self.assertTrue(plan.max() > 1)
        np.testing.assert_allclose(np.rot90(plan, 2), self.plan(np.rot90(a, 2), 47), atol=1e-4)
        self.w.fill(0)
        self.w[70:74, 56:60] = 1
        self.assertFalse(self.plan(a).any())

    def test_all_strengths_reject_isolated_pixels(self):
        draft = np.zeros((*self.w.shape, 2), 'f')
        draft[20:26, 20:26, 0] = .65
        draft[22, 22, 0] = 4
        draft[30, 30, 1] = 3
        plan = api['islands665'](draft, 100)
        for factor, count in [(1., 36), (.73, 0), (.42, 0)]:
            edited = api['shift665'](plan, factor).any(2)
            self.assertEqual(edited.sum(), count)

    def test_quantized_luma_and_order_over_entire_range(self):
        red, yellow = np.meshgrid(np.linspace(0, 6, 241), np.linspace(0, 4, 161))
        plan = np.dstack((red, yellow)).astype('f')
        last = np.zeros_like(plan)
        for factor in [.42, .73, 1.]:
            shift = api['shift665'](plan, factor)
            self.assertLessEqual(np.abs(shift).max(), 6)
            self.assertLessEqual(np.abs(shift @ np.array([299, 587, 114])).max(), 500)
            reductions = np.diff(shift, axis=2)
            self.assertTrue((reductions >= last).all())
            last = reductions

    def test_reject_invalid_evidence(self):
        for d in (24, np.nan, np.inf):
            with self.assertRaises(ValueError):
                self.plan(self.photo, d)
        wrong = self.photo.copy()
        wrong[10, 10, 0] += 1
        with self.assertRaises(ValueError):
            self.plan(wrong, original=self.photo)
        for value in [np.nan, -.1, 1.01]:
            self.w[20, 20] = value
            with self.assertRaises(ValueError):
                self.plan(self.photo)
        for value in [np.nan, -1., 7.]:
            with self.assertRaises(ValueError):
                api['shift665'](np.full((1, 2, 2), value), .73)

    def test_independent_pixel_audit_detects_tampering(self):
        plan = self.plan(self.photo)
        face = (self.photo+api['shift665'](plan, .73)).astype('uint8')
        ok = self.w > 0
        ok[10, 10] = False
        def check(a):
            return audit.check_shift(self.photo, a, self.photo, np.s_[:, :], plan,
                                     .73, ok, np.zeros_like(plan))
        info, _ = check(face)
        self.assertGreater(info['changed'], 0)
        for x, y, change in [(10, 10, (1, 1, 1)), (60, 74, (1, 1, 1)), (140, 74, (1, 0, 0))]:
            bad = face.copy()
            bad[y, x] = bad[y, x]+change
            with self.assertRaises(ValueError):
                check(bad)


if __name__ == '__main__':
    unittest.main()
