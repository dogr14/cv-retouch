"""Synthetic edge controls and end-to-end invariants for M6.6."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np


def load(name):
    file = Path(__file__).resolve().parents[1]/'examples'/(name+'.py')
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


batch = load('batch_m66')
structure = load('structure_m66')


class EdgeProtectionTests(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((132, 160))
        self.rgb = np.full((132, 160, 3), [186, 150, 130], np.uint8)
        self.w = np.ones(self.x.shape, 'f')

    def gate(self, d=100):
        fields = dict(peak=self.w*5)
        structure.protect_structure(self.rgb, self.w, d, fields, {})
        return fields['structure']

    def test_flat_and_gradual_light_are_retained(self):
        self.assertFalse(self.gate().any())
        self.rgb += (self.x//4).astype('uint8')[..., None]
        self.assertFalse(self.gate().any())

    def test_slanted_step_at_two_scales(self):
        dist = self.x-45-self.y//2
        self.rgb[dist >= 0] -= 32
        for d in (65, 470):
            edge = self.gate(d)
            self.assertGreater(edge[dist == 0].mean(), .8)
            self.assertLess(edge[np.abs(dist) > 38].mean(), .01)

    def test_strand_and_equal_luminance_boundary(self):
        self.rgb[:, 80] -= 60
        self.assertGreater(self.gate()[6:-6, 80].mean(), .8)
        self.rgb[:, 80:] = [226, 130, 130]
        self.assertGreater(self.gate()[6:-6, 80].mean(), .65)

    def test_weak_support_and_locked_color(self):
        self.w[:, :70] = 0
        self.w[:, 70:92] = .03
        self.rgb[:, 84:86] -= 80
        before = self.gate()
        self.assertFalse(before[:, :85].any())
        self.rgb[:, :70] = [0, 0, 255]
        np.testing.assert_array_equal(before, self.gate())

    def test_isotropic_texture_is_not_an_edge(self):
        noise = np.random.default_rng(827).normal(0, 4, self.w.shape)
        self.rgb = (self.rgb+noise[..., None]).astype('uint8')
        self.assertLess(self.gate().mean(), .05)

    def test_reject_bad_plan(self):
        for bad in (np.nan, 14.01):
            with self.assertRaises(ValueError):
                structure.protect_structure(self.rgb, self.w, 100, dict(peak=self.w*bad), {})

    def test_assembled_worker_keeps_plan_and_quantized_bounds(self):
        self.rgb[:, 80:] -= 23
        self.w[:, :10] = 0
        self.w[:, 10:20] = np.linspace(0, 1, 10)
        p = np.zeros((68, 2), 'f')
        p[36:42], p[42:48], p[8] = (46, 42), (114, 42), (80, 115)
        old, new = ({'__name__': 'unit'} for _ in range(2))
        exec(batch.baseline.assemble(), old)
        exec(batch.assemble(), new)
        base, _ = old['skin_plan'](self.rgb, self.w, 68, p)
        plan, info = new['skin_plan'](self.rgb, self.w, 68, p)
        repeat, _ = new['skin_plan'](self.rgb, self.w, 68, p)
        np.testing.assert_array_equal(plan['peak'], repeat['peak'])
        np.testing.assert_array_equal(plan['baseline_peak'], base['peak'])
        self.assertGreater(info['structure']['reduced_pixels'], 0)
        rgba = np.dstack((self.rgb, np.where(self.w > 0, 255, 30).astype('uint8')))
        last = np.zeros_like(self.w)
        for strength in new['STRENGTHS'].values():
            out = new['render_skin'](rgba, plan['peak'], strength)
            delta = batch.audit.validate_delta(rgba, out, self.w > 0)
            prev = np.rint(base['peak']*strength)
            self.assertTrue((prev*delta >= 0).all())
            self.assertTrue((np.abs(prev) >= np.abs(delta)).all())
            self.assertTrue((np.abs(delta) >= last).all())
            # The shadow side receives the baseline lift, the lit side does not.
            self.assertGreater(np.abs(delta[:, 105:135]).sum(), 0)
            np.testing.assert_array_equal(delta[:, 105:135], prev[:, 105:135])
            last = np.abs(delta)
