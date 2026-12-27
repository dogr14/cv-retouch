"""Verify that recovery affects only missing shadow relief on quiet skin."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np


spec = importlib.util.spec_from_file_location(
    'batch_m661', Path(__file__).resolve().parents[1]/'examples/batch_m661.py')
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
worker = {'__name__': 'unit'}
exec(batch.assemble(), worker)


class AdaptiveSkinTests(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((96, 112, 3), [180, 147, 130], np.uint8)
        self.w = np.ones(self.rgb.shape[:2], 'f')
        self.conf = np.zeros_like(self.w)

    def weight(self, d=74):
        return worker['recovery_weight'](self.rgb, self.w, d, self.conf)

    def apply(self, old, base, d=74):
        fields = dict(peak=old, baseline_peak=base, confidence=self.conf)
        meta = {}
        worker['recover_shadows'](self.rgb, self.w, d, fields, meta)
        return fields['peak'], meta['recovery']['detail_scale']

    def test_native_boundary_color_and_strand(self):
        self.rgb[:, :30] -= 40
        self.rgb[:, 50] -= 35
        self.rgb[:, 80:] = [220, 127, 130]
        alpha = self.weight()
        for x in (29, 30, 49, 50, 51, 79, 80):
            self.assertFalse(alpha[:, x].any())
        self.assertGreater(alpha[48, 34], .98)
        self.assertGreater(alpha[48, 66], .98)
        self.assertGreater(alpha[48, 32], alpha[48, 31])

    def test_locked_values_do_not_influence_weights(self):
        self.w[:, 20:24] = 0
        self.w[:, 65:75] = .05
        self.conf[47, 55] = .8
        before = self.weight()
        self.rgb[:, 20:24] = [255, 0, 0]
        np.testing.assert_array_equal(self.weight(), before)
        self.assertFalse(before[:, 19:25].any())
        self.assertFalse(before[:, 64:76].any())
        self.assertFalse(before[46:49, 54:57].any())

    def test_rotation_smooth_gradient_and_scale(self):
        self.rgb += (np.arange(112)//3).astype('uint8')[None, :, None]
        self.rgb[23:32, 35:60] = 250
        alpha = self.weight()
        self.assertEqual(alpha[28, 44], 0.)
        self.assertGreater(alpha[70, 48], .95)
        self.assertLess(self.weight(128).max(), .6)
        self.assertFalse(self.weight(160).any())
        self.rgb, self.w, self.conf = map(np.rot90, (self.rgb, self.w, self.conf))
        np.testing.assert_allclose(np.rot90(alpha), self.weight(), atol=1e-6)

    def test_no_invention_or_shadow_deepening(self):
        old = self.w*1.2
        for a, b, d in ((old, old, 60), (-old, -old*2, 60), (old, old*2, 360)):
            np.testing.assert_array_equal(self.apply(a, b, d)[0], a)
        with self.assertRaises(ValueError):
            self.apply(old, -old)

    def test_reject_artificial_texture_in_flat_patch(self):
        spikes = np.zeros_like(self.w)
        spikes[::2, ::2] = 3.
        self.assertEqual(worker['_detail_scale661'](self.rgb, self.w, 60, self.w, spikes), 0.)

    def test_matched_bounds_and_replay_on_noisy_skin(self):
        noise = np.random.default_rng(70).normal(0, 1, self.w.shape)
        self.rgb = np.rint(self.rgb+noise[..., None]).astype('uint8')
        self.w[:, :8] = 0
        # Model a mildly smoothed patch with a missing low-frequency lift.
        old = self.w*np.clip(1.-.4*noise, .1, 2).astype('f')
        base = old+self.w*1.25
        out, gain = self.apply(old, base)
        self.assertGreater(gain, 0)
        np.testing.assert_array_equal(out, self.apply(old, base)[0])
        self.assertTrue(np.all((old <= out) & (out <= base)))
        self.assertGreater(np.count_nonzero(np.rint(out*.73) > np.rint(old*.73)), 50)
        last = np.zeros_like(old)
        for factor in worker['STRENGTHS'].values():
            rendered = worker['render_skin'](self.rgb, out, factor)
            change = batch.m66.audit.validate_delta(self.rgb, rendered, self.w > 0)
            self.assertTrue((change >= last).all())
            self.assertTrue((change >= np.rint(old*factor)).all())
            self.assertTrue((change <= np.rint(base*factor)).all())
            last = change
