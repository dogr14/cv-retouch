import importlib.util
import json
from pathlib import Path
import unittest

import cv2 as cv
import numpy as np


spec = importlib.util.spec_from_file_location(
    'spots_m651',Path(__file__).resolve().parents[1]/'examples/spots_m651.py')
spots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spots)


class SpotReviewTests(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((128,168,3),(190,154,134),np.uint8)
        self.weight = np.zeros(self.rgb.shape[:2],np.float32)
        self.weight[7:-8,10:-10] = .65
        self.warm = (186,137,121)

    def run_spots(self,d=110):
        original = self.rgb.copy()
        support = self.weight.copy()
        meta = {}
        delta,confidence = spots.spot_correction(self.rgb,self.weight,d,meta)
        np.testing.assert_array_equal(self.rgb,original)
        np.testing.assert_array_equal(self.weight,support)
        json.dumps(meta,allow_nan=False)
        info = meta['spots']
        self.assertEqual(info['regions'],len(info['points']))
        self.assertLessEqual(info['regions'],6)
        self.assertEqual(info['applied'],sum(p['applied'] for p in info['points']))
        self.assertEqual(info['pixels'],np.count_nonzero(delta))
        for image,limit in ((delta,6.),(confidence,1.)):
            self.assertEqual(image.dtype,np.float32)
            self.assertEqual(image.shape,support.shape)
            self.assertTrue(np.isfinite(image).all())
            self.assertTrue((image>=0).all() and (image<=limit).all())
            self.assertFalse(image[support==0].any())
        for p in info['points']:
            x,y = p['x'],p['y']
            self.assertGreater(confidence[y,x],0)
            self.assertEqual(bool(delta[y,x]>0),p['applied'])
        return delta,confidence,info

    def test_warm_spot_and_neutral_review_only(self):
        cv.circle(self.rgb,(64,40),2,self.warm,-1)
        cv.circle(self.rgb,(100,40),3,(185,149,129),-1)
        delta,confidence,info = self.run_spots()
        self.assertEqual((info['regions'],info['applied']),(2,1))
        self.assertGreater(delta[40,64],1.)
        self.assertGreater(confidence[40,100],0.)
        self.assertFalse(delta[:,85:].any())
        self.weight[self.weight>0] = 1
        np.testing.assert_array_equal(self.run_spots()[0],delta)

    def test_single_response_across_scales(self):
        for d,r in [(70,2),(240,4),(320,6),(680,11)]:
            with self.subTest(eye=d):
                self.rgb[:] = (190,154,134)
                cv.circle(self.rgb,(65,63),r,self.warm,-1)
                _,_,info = self.run_spots(d)
                self.assertEqual((info['regions'],info['applied']),(1,1))
                self.assertGreaterEqual(len(info['radii_px']),2)

    def test_soft_response_and_weak_support(self):
        y,x = np.indices(self.weight.shape)
        g = np.exp(-((x-64)**2+(y-40)**2)/10)
        self.rgb = np.rint(self.rgb-g[...,None]*np.array((5,20,16))).astype('uint8')
        self.assertEqual(self.run_spots()[2]['applied'],1)
        self.weight[self.weight>0] = .25
        delta,_,info = self.run_spots()
        self.assertEqual((info['regions'],info['applied']),(1,0))
        self.assertFalse(delta.any())

    def test_veto_paint_deep_mark_strand_glint_and_lock(self):
        cv.circle(self.rgb,(29,35),2,(110,66,46),-1)
        cv.circle(self.rgb,(52,36),2,(204,130,120),-1)
        cv.line(self.rgb,(22,67),(92,58),self.warm,2)
        cv.circle(self.rgb,(97,38),2,self.warm,-1)
        cv.circle(self.rgb,(101,39),1,(247,232,171),-1)
        cv.circle(self.rgb,(64,90),2,self.warm,-1)
        self.weight[90,64] = 0
        self.assertEqual(self.run_spots()[2]['regions'],0)
        self.weight[:] = 0
        self.assertEqual(self.run_spots()[2]['regions'],0)

    def test_limit_and_repeatability(self):
        for x in range(25,144,16):
            cv.circle(self.rgb,(x,40),2,self.warm,-1)
        first = self.run_spots()
        self.assertEqual(first[2]['regions'],6)
        self.assertEqual(self.run_spots()[2],first[2])

    def test_texture_and_input_validation(self):
        noise = np.random.default_rng(650).integers(-4,5,self.rgb.shape)
        self.rgb = (self.rgb+noise).astype('uint8')
        self.assertFalse(self.run_spots()[0].any())
        with self.assertRaises(ValueError):
            self.run_spots(np.nan)
        self.weight[0,0] = np.nan
        with self.assertRaises(ValueError):
            self.run_spots()
