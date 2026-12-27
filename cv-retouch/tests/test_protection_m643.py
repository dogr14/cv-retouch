"""M6.4.3 GPU detector geometry and hard protection checks."""
import unittest
from pathlib import Path
import importlib.util
import numpy as np


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1]/'examples'/(name+'.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ProtectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = {'__name__':'test'}
        exec(load('batch_m643').assemble(), cls.worker)

    def test_no_weak_competitor_edits(self):
        hit = dict(native=(0,0,50,60),box=(0,0,50,60),score=.94,scale=1.,turn=0)
        weak = dict(hit,native=(120,0,50,60),box=(120,0,50,60),score=.74)
        chosen, subjects = self.worker['choose_subject']([hit,hit,weak],None,{})
        self.assertEqual(chosen['id'],1)
        lock = self.worker['other_faces']((200,400),(100,200),(100,10,360,160),subjects,1)
        self.assertTrue(lock[0:110,140:240].all())
        self.assertFalse(lock[0,0])

    def test_containment_and_distinct_people(self):
        duplicate = self.worker['_subject_duplicate']
        self.assertTrue(duplicate((30,30,100,150),(49,64,62,80)))
        self.assertFalse(duplicate((30,30,100,150),(97,60,84,100)))

    def test_decode_padding(self):
        outputs = [np.zeros((1,(640//s)**2,c),np.float32)
                   for c in (1,1,4,10) for s in (8,16,32)]
        for index in [10*80+10, 70*80+10]:
            outputs[0][0,index,0]=outputs[3][0,index,0]=.9
            outputs[6][0,index,2:] = np.log(5.)
        hits = self.worker['decode_yunet'](outputs,(2,3,640,320))
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0][0],(62,63,40,40))

    def test_lock_and_feather(self):
        area = np.ones((150,200),bool)
        locks = {'nose':~area, 'line':~area}
        locks['nose'][50:75,100:125] = True
        locks['line'][20:90,80] = True
        ok, weight = self.worker['final_weights'](area,area.astype('f'),locks,80.)
        self.assertFalse(weight[~ok].any())
        self.assertFalse(ok[50,80] or ok[51,101])
        self.assertTrue(0 < weight[51,81] < 1)
        self.assertEqual(weight[50,50],1.)
