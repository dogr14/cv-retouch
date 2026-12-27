"""Photometric and anatomical controls for the M6.6.4 opt-in trial."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np


spec = importlib.util.spec_from_file_location(
    'batch_m664', Path(__file__).resolve().parents[1]/'examples/batch_m664.py')
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
api = {'__name__': 'unit'}
exec(batch.assemble(), api)


class SculptTests(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((320, 300), dtype='f')
        self.p = np.zeros((68, 2), 'f')
        self.p[36:42], self.p[42:48] = (100, 104), (200, 104)
        self.p[27], self.p[33] = (150, 104), (150, 178)
        self.p[48], self.p[54] = (115, 220), (185, 220)
        self.p[57], self.p[8] = (150, 230), (150, 279)
        self.p[3], self.p[13] = (50, 196), (250, 196)
        self.w = (np.hypot((self.x-150)/113, (self.y-148)/140) < 1).astype('f')
        self.reserved = np.zeros_like(self.w, bool)
        self.structure, self.spots = np.zeros_like(self.w), np.zeros_like(self.w)
        self.flat = np.full((*self.w.shape, 3), (181, 148, 129), np.uint8)
        self.rgb = self.light(1)

    def light(self, sign):
        return (self.flat+np.rint(sign*(self.x-150)*.26)[..., None]).astype('uint8')

    def plan(self, original=None):
        return api['sculpt'](self.rgb if original is None else original, self.rgb, self.w,
                             self.p, 100., self.structure, self.spots, self.reserved)

    def test_reversed_key_light_and_shadow(self):
        a, _, info = self.plan()
        self.assertTrue(info['bilateral'])
        self.assertGreater(info['right_minus_left'], 15)
        self.assertGreater(a[155, 200], 4)
        self.assertLess(a[191, 75], -3)
        self.assertEqual(a[155, 100], 0)
        self.assertEqual(a[191, 225], 0)
        self.rgb = self.light(-1)
        b, _, info = self.plan()
        self.assertLess(info['right_minus_left'], -15)
        self.assertGreater(b[155, 100], 4)
        self.assertLess(b[191, 225], -3)
        np.testing.assert_allclose(a[:, 1:], b[:, :0:-1], atol=.001)

    def test_soft_frontal_rolloff_and_drift(self):
        self.rgb = self.flat
        a, zones, _ = self.plan()
        self.assertGreater(a[51, 150], .5)
        self.assertGreater(a[250, 150], .5)
        self.assertTrue(set(np.unique(zones)) == {0, 1, 2, 3})
        self.assertGreater(a[155, 100], 1)
        self.assertLess(a[191, 75], -1)
        self.assertLess(np.abs(a).max(), 2.5)
        self.assertLessEqual(abs(a[self.w > .35].mean()), .381)

    def test_locked_colors_spots_earlier_relief_and_edges(self):
        self.w[150:170, 177:195] = 0
        self.reserved[142:151, 189:218] = True
        self.spots[161:166, 201:206] = .2
        self.structure[174:199, 70:80] = 1
        a = self.plan()[0]
        locked = (self.w == 0) | self.reserved | (self.spots > 0)
        self.rgb[locked] = [255, 0, 238]
        b = self.plan()[0]
        self.assertFalse(b[locked | (self.structure == 1)].any())
        np.testing.assert_array_equal(a, b)

    def test_glints_deep_shadows_makeup_and_transparency(self):
        self.rgb[150:161, 192:201] = [255, 240, 230]
        self.rgb[162:173, 201:212] = [221, 105, 165]
        self.rgb[186:197, 65:78] = [35, 26, 18]
        alpha = np.full(self.w.shape, 255, np.uint8)
        alpha[154, 210] = 99
        self.rgb = np.dstack((self.rgb, alpha))
        delta = self.plan()[0]
        for xy in ((155, 198), (167, 207), (190, 73), (154, 210)):
            self.assertEqual(delta[xy], 0.)
        output, _ = api['render664'](self.rgb, self.rgb, delta, 1)
        np.testing.assert_array_equal(output[..., 3], alpha)

    def test_one_sided_and_unusable_support(self):
        self.w[:, :150] = 0
        delta, _, info = self.plan()
        self.assertFalse(info['bilateral'])
        self.assertFalse(delta[:, :150].any())
        self.w.fill(0)
        self.assertFalse(self.plan()[0].any())
        self.w.fill(1)
        self.p[8] = (150, 90)
        self.assertFalse(self.plan()[0].any())
        self.p[8] = np.nan
        with self.assertRaises(ValueError):
            self.plan()

    def test_rotation_small_face_and_replay(self):
        a = self.plan()[0]
        np.testing.assert_array_equal(a, self.plan()[0])
        width = self.rgb.shape[1]
        self.rgb, self.w, self.structure, self.spots, self.reserved = map(
            np.rot90, (self.rgb, self.w, self.structure, self.spots, self.reserved))
        self.p = np.stack((self.p[:, 1], width-1-self.p[:, 0]), axis=1)
        np.testing.assert_allclose(np.rot90(a), self.plan()[0], atol=.001)
        image = self.rgb[::2, ::2]
        small, _, stats = api['sculpt'](image, image, self.w[::2, ::2], self.p/2, 50,
                                        self.structure[::2, ::2], self.spots[::2, ::2],
                                        self.reserved[::2, ::2])
        # The smooth small face needs reduced gain to avoid visible steps.
        self.assertTrue(0 < stats['detail_scale'] < 1.)
        self.assertGreater(np.rint(.73*small).max(), 0)
        self.assertLess(np.rint(.73*small).min(), 0)

    def test_taper_and_artificial_texture(self):
        raw = np.full_like(self.w, 7.)
        raw[:, 150:] = -7.
        raw[60:70] = 0
        delta = api['taper664'](raw, 100.)
        self.assertTrue((delta*raw >= 0).all())
        self.assertTrue((np.abs(delta) <= np.abs(raw)).all())
        for axis in (0, 1):
            self.assertLessEqual(float(np.abs(np.diff(delta, axis=axis)).max()), .68001)
        checker = np.where((self.y+self.x)%2, 6., -6.).astype('f')
        self.assertEqual(api['detail_gain664'](self.flat, self.w, 100, self.w > .35, checker), 0.)

    def test_signed_strengths_preserve_channel_differences_and_headroom(self):
        original = self.rgb.copy()
        original[155, 200] -= 13
        original[191, 75] += 14
        delta = self.plan(original)[0]
        self.assertLessEqual(delta[155, 200], 1)
        self.assertEqual(delta[191, 75], 0)
        last = np.zeros_like(delta)
        for factor in api['STRENGTHS'].values():
            out, shift = api['render664'](original, self.rgb, delta, factor)
            self.assertTrue((last*shift >= 0).all())
            self.assertTrue((np.abs(shift) >= np.abs(last)).all())
            self.assertTrue(((out.astype('i2')-self.rgb) == shift[..., None]).all())
            self.assertLessEqual(np.abs(out.astype('i2')-original).max(), 14)
            last = shift
        delta[155, 200] = 9
        with self.assertRaises(ValueError):
            api['render664'](original, self.rgb, delta, 1)
