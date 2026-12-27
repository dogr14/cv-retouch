import importlib.util
from pathlib import Path
import unittest

import numpy as np


def module(name):
    file = Path(__file__).resolve().parents[1]/'examples'/(name+'_m651.py')
    spec = importlib.util.spec_from_file_location(name,file)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


worker = module('spot_preview')
review = module('spot_review')


class LocalTrials(unittest.TestCase):
    def setUp(self):
        self.w = np.ones((32,42),'f')
        self.w[:3] = 0
        self.loc = (19,16,4)
        self.original = np.full((32,42,4),[175,140,110,255],'uint8')
        self.original[:3,:,3] = 44
        self.original[14:19,17:22,:3] -= 12
        self.base = self.original.copy()
        self.base[15:18,18:21,:3] += 2

    def preview(self,strength=1.):
        return worker.preview(self.original,self.base,self.w,*self.loc,strength)

    def check(self,image):
        return review.verify_pixels(self.original,self.base,image,self.w,*self.loc)

    def test_isolated_preview_and_coverage(self):
        previous = np.zeros(self.w.shape)
        for strength in (.42,.73,1.):
            result = self.preview(strength)
            stats = self.check(result)
            self.assertGreater(stats['changed'],0)
            self.assertLessEqual(stats['lift'],7)
            delta = result[...,0].astype('int16')-self.base[...,0]
            self.assertTrue((delta>=previous).all())
            previous = delta
            mask = np.zeros_like(self.w,dtype=bool)
            for dx,dy,width in stats['runs']:
                mask[16+dy,19+dx:19+dx+width] = True
            np.testing.assert_array_equal(mask,delta>0)
            np.testing.assert_array_equal(result[...,3],self.original[...,3])

    def test_off_axis_lighting_is_not_a_spot(self):
        self.original[:,:,:3] = 100+np.arange(42)[None,:,None]
        self.base = self.original.copy()
        np.testing.assert_array_equal(self.preview(),self.base)

    def test_source_headroom_and_saturated_channels(self):
        self.original[16,19,:3] = self.base[16,19,:3]-14
        self.base[16,18,0] = 254
        self.original[16,18,0] = 252
        result = self.preview()
        self.assertEqual(self.check(result)['total_max'],14)
        np.testing.assert_array_equal(result[16,18:20],self.base[16,18:20])

    def test_refuse_boundary_alpha_or_mask_contact(self):
        self.w[10,19] = 0
        with self.assertRaises(ValueError):
            self.preview()
        self.w[10,19] = 1
        self.base[18,12,3] = 180
        with self.assertRaises(ValueError):
            self.preview()
        self.loc = (4,10,4)
        with self.assertRaises(ValueError):
            self.preview()

    def test_audit_rejects_outside_changes_darkening_and_excess(self):
        for pos,shift in [((29,28),1),((16,19),-1),((16,19),8)]:
            wrong = self.base.copy()
            wrong[pos][:3] = wrong[pos][:3].astype('int16')+shift
            with self.assertRaises(ValueError):
                self.check(wrong)
