import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np


def module(name):
    file = Path(__file__).resolve().parents[1]/'examples'/(name+'_m651.py')
    spec = importlib.util.spec_from_file_location(name,file)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


class SkinUpdate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = {'__name__':'test'}
        exec(module('batch').assemble(),cls.worker)
        cls.checks = module('compare')

    def test_visibility_threshold_uses_absolute_shift_and_core_only(self):
        src = np.full((1,5,3),100,'uint8')
        w = np.array([[1,1,1,.3,0]],'f')
        out = (src+np.array([-3,2,4,7,0])[:,None]).astype('uint8')
        stats = self.checks.stats(src,out,w,dict(max_delta=7,avg_abs=3.))
        self.assertEqual(stats['fraction_ge3'],.666667)
        out[0,-1]+=1
        with self.assertRaises(ValueError):
            self.checks.stats(src,out,w,stats)

    def test_review_only_rejects_spot_adjustment(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            point = dict(x=1,y=2,score=.51,applied=False)
            report = dict(spots=dict(regions=1,points=[point]),patch_xyxy=[4,5,9,11])
            weight = np.ones((14,15),'f')
            signal = np.zeros((6,5),'f')
            signal[2,1] = .51
            for field in (signal,signal*0):
                np.savez(root/'corrections.npz',spots=field,confidence=signal)
                if field.any():
                    with self.assertRaises(ValueError):
                        self.checks.spot_evidence(report,root,weight)
                else:
                    result = self.checks.spot_evidence(report,root,weight)
                    self.assertEqual(result['review_only'],1)
                    weight[7,5] = 0
                    with self.assertRaises(ValueError):
                        self.checks.spot_evidence(report,root,weight)

    def test_integrated_three_levels(self):
        y,x = np.indices((130,150),dtype='f')
        w = np.clip((51-np.hypot(x-75,y-65))/8,0,1)
        src = np.full((130,150,4),[180,143,127,255],'uint8')
        src[w==0,3] = 90
        src[55:74,59:78,:3] -= 9
        p = np.zeros((68,2),'f')
        p[36:42],p[42:48],p[8] = (48,40),(102,40),(75,113)
        f,report = self.worker['skin_plan'](src[...,:3],w,54,p)
        self.assertIn('tone',report)
        self.assertIn('points',report['spots'])
        previous = np.zeros(w.shape)
        for strength in self.worker['STRENGTHS'].values():
            out = self.worker['render_skin'](src,f['peak'],strength)
            delta = self.checks.audit.validate_delta(src,out,w>0)
            self.assertTrue(np.all(np.abs(delta)>=previous))
            self.assertGreater(delta.max(),0)
            previous = np.abs(delta)

    def test_empty_comparison_and_review_shell(self):
        self.assertIsNone(self.checks.summarize([])['levels']['light']['current']['fraction_ge3'])
        shell = module('review').template()
        self.assertEqual(shell.count('id="mark"'),1)
        self.assertEqual(shell.count('id="records"'),1)
        self.assertIn('M6.5 同档',shell)
