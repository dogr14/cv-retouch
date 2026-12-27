"""Unit and renderer checks for the M6.5.1 soft shadow lift."""
import importlib.util
import json
from pathlib import Path
import unittest

import numpy as np


def load(name):
    path = Path(__file__).resolve().parents[1]/'examples'/(name+'.py')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tone = load('tone_m651')
skin = load('skin_m65')
audit = load('audit_m65')


class AdaptiveToneTests(unittest.TestCase):
    def setUp(self):
        y,x = np.indices((130,160), dtype='f')
        self.w = np.clip((52-np.hypot(x-80,y-65))/10,0,1)
        self.rgb = np.full((130,160,3),[185,152,126],np.uint8)
        self.center = np.s_[55:75,50:70]
        self.rgb[44:86,40:80] -= 13
        self.points = np.zeros((68,2), dtype='f')

    def plan(self, image, previous=None, fine=1.):
        if previous is None:
            previous = np.zeros_like(self.w)
        fields = dict(peak=previous)
        meta = dict(frequency=dict(fine_mad=fine))
        tone.adapt_tone(image,self.w,64,self.points,fields,meta)
        json.dumps(meta,allow_nan=False)
        self.assertEqual(fields['peak'].dtype,np.float32)
        return fields['peak'],meta['tone']

    def test_mild_shadow_with_flat_detail_and_lit_surroundings(self):
        lift,info = self.plan(self.rgb)
        self.assertGreater(lift[self.center].mean(),3.)
        self.assertEqual(lift[65,100],0)
        self.assertEqual(info['pixels'],int((lift>=.5).sum()))
        self.assertTrue((lift<=4.75*self.w+1e-5).all())
        self.assertFalse(lift[self.w==0].any())
        uniform = np.full_like(self.rgb,157)
        self.assertFalse(self.plan(uniform)[0].any())

    def test_does_not_lift_deep_or_sharply_bounded_shadows(self):
        image = self.rgb.copy()
        image[44:86,40:80] -= 68
        lift,_ = self.plan(image)
        self.assertEqual(float(lift[self.center].max()),0.)
        self.assertEqual(lift[65,79],0.)

    def test_locked_color_does_not_bias_nearby_pixels(self):
        self.w[56:73,54:58] = 0
        painted = self.rgb.copy()
        painted[self.w==0] = [0,30,255]
        np.testing.assert_array_equal(self.plan(painted)[0], self.plan(self.rgb)[0])

    def test_rounded_artificial_texture_reduces_shared_gain(self):
        smooth = np.full_like(self.rgb,170)
        empty = np.zeros_like(self.w)
        step = empty.copy()
        step[::2,::2] = 3
        corrected,scale = tone.limit_quantization(smooth,self.w,64,empty,step*self.w)
        self.assertEqual(scale,0)
        np.testing.assert_array_equal(corrected,empty)
        constant = np.where(self.w>0,3.,0.).astype('f')
        self.assertEqual(tone.limit_quantization(smooth,self.w,64,empty,constant)[1],1.)

    def test_adaptation_tapers_with_strength_and_low_detail(self):
        weak,_ = self.plan(self.rgb)
        muted,_ = self.plan(self.rgb,fine=.1)
        self.assertLess(muted[self.center].mean(),weak[self.center].mean())
        strong = self.w*5
        output,stats = self.plan(self.rgb,previous=strong)
        self.assertEqual(stats['gain'],0.)
        np.testing.assert_array_equal(output,strong)

    def test_preserves_pore_contrast_and_all_renderer_guards(self):
        # Synthetic small, alternating luminance details in the shadow core.
        image = self.rgb.copy()
        image[50:80:2,48:72:2] -= 3
        image[57,45] = [254,150,135]
        image[60,45] = [1,150,135]
        old = np.zeros_like(self.w)
        old[65,60] = 13
        peak,_ = self.plan(image,previous=old)
        self.assertEqual(peak[65,60],14)
        self.assertEqual(peak[57,45],0)
        self.assertEqual(peak[60,45],0)
        src = np.dstack((image,np.where(self.w>0,255,77).astype(np.uint8)))
        last = np.zeros_like(self.w)
        for value in skin.STRENGTHS.values():
            output = skin.render_skin(src,peak,value)
            step = audit.validate_delta(src,output,self.w>0)
            self.assertTrue((np.abs(step)>=last).all())
            self.assertEqual(int(output[61,64,0])-int(output[60,64,0]),3)
            last = np.abs(step)

    def test_invalid_support_and_peak_raise(self):
        a = self.w.copy()
        a[0,0] = 1.
        with self.assertRaises(ValueError):
            self.plan(self.rgb,previous=a)
        with self.assertRaises(ValueError):
            self.plan(self.rgb,previous=self.w*15)
        self.w[:] = 0.
        with self.assertRaises(ValueError):
            self.plan(self.rgb)
