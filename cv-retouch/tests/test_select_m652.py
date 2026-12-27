import copy
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

spec = importlib.util.spec_from_file_location(
    'select_m652',Path(__file__).resolve().parents[1]/'examples/select_m652.py')
selective = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selective)
worker = selective.module('worker_m652')


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        records = {}
        labels = []
        for i in range(3):
            state = 'candidate' if i<2 else 'skip_pose'
            report = dict(chosen=i+1,state=state,version='M6.5.1',
                          spots=dict(points=[dict(applied=k==4) for k in range(5)]))
            row = dict(round=f'{i+1:03d}-skin{i+1}',source='test.png',group='selected',
                       state=state,report=report,input_sha256='a'*64)
            records[row['round']] = (row,{})
            labels.append(dict(**selective.feedback.identity(row),rating=dict.fromkeys(selective.LEVELS),
                               preference=None,note='',decision=None,spots=[None]*5 if i<2 else []))
        self.ctx = dict(records=records,audit_sha256='b'*64)
        self.doc = dict(version='M6.5.1',labels=labels)
        self.label = labels[0]

    def selected(self):
        return selective.selection(self.ctx,self.doc)

    def test_empty_plan_never_starts_job(self):
        self.assertEqual(self.selected(),[])
        self.assertIsNone(selective.process(self.ctx,[],'apply'))
        self.label['preference'] = 'strong'
        self.label['rating']['strong'] = 'natural'
        self.label['note'] = 'soften'
        self.assertEqual(self.selected(),[])

    def test_only_explicit_marks_across_all_strengths(self):
        self.label['spots'] = ['soften','keep','uncertain',None,'soften']
        self.assertEqual(self.selected(),[dict(round='001-skin1',points=[1],levels=list(selective.LEVELS))])
        self.label.update(preference='balanced',spots=['soften','keep','soften',None,None])
        self.doc['labels'].reverse()
        self.assertEqual(self.selected(),[dict(round='001-skin1',points=[1,3],levels=['balanced'])])

    def test_same_photo_different_person_and_veto(self):
        self.label['spots'][0] = 'soften'
        self.doc['labels'][1]['spots'][2] = 'soften'
        for veto in ('original','none'):
            self.label['preference'] = veto
            self.assertEqual([r['round'] for r in self.selected()],['002-skin2'])

    def test_approval_binding_and_stale_decisions(self):
        self.label['spots'][2] = 'soften'
        items = self.selected()
        self.doc['selection'] = dict(version='M6.5.2',audit_sha256=self.ctx['audit_sha256'],items=items)
        self.assertEqual(items,self.selected())
        self.label['spots'][1] = 'soften'
        with self.assertRaises(ValueError):
            self.selected()
        self.label['spots'][1] = None
        self.doc['selection']['audit_sha256'] = 'c'*64
        with self.assertRaises(ValueError):
            self.selected()

    def test_no_drafts_duplicates_unknown_or_malformed_authorizations(self):
        for field,bad in (('draft',True),('extra',[]),('selection',None)):
            with self.assertRaises(ValueError):
                selective.selection(self.ctx,dict(self.doc,**{field:bad}))
        for key,value in [('chosen',True),('round','002-skin2'),('proof','unbound'),('spots',['soften']),
                          ('preference','guess'),('spots',['apply']*5),('input_sha256','wrong')]:
            data = copy.deepcopy(self.doc)
            data['labels'][0][key] = value
            with self.assertRaises(ValueError):
                selective.selection(self.ctx,data)
        data = copy.deepcopy(self.doc)
        data['labels'][-1]['spots'] = ['soften']
        with self.assertRaises(ValueError):
            selective.selection(self.ctx,data)


class CompositeTests(unittest.TestCase):
    def setUp(self):
        self.original = np.full((16,24,4),(157,133,120,255),np.uint8)
        self.original[:3,:,3] = 100
        self.w = np.ones((16,24),'f')
        self.w[:3] = 0
        self.base = self.original.copy()
        self.base[7,3:16,:3]+=3

    def tile(self,x,shift=3):
        data = self.base[3:12,x-4:x+5].copy()
        data[4,4,:3] += shift
        return dict(left=x-4,top=3,x=x,y=7,changed=1,lift=shift,runs=[[0,0,1]]),data

    def combine(self,*tiles):
        return worker.composite(self.original,self.base,self.w,tiles)

    def test_overlapping_contexts_do_not_erase_earlier_changes(self):
        a,b = self.tile(7),self.tile(10,5)
        result,stats = self.combine(a,b)
        self.assertEqual(stats,dict(changed=2,max_lift=5))
        np.testing.assert_array_equal(result,self.combine(b,a)[0])
        np.testing.assert_array_equal(result[...,3],self.original[...,3])
        np.testing.assert_array_equal(result[7,[7,10],0],[163,165])
        self.assertEqual(result[7,9,0],self.base[7,9,0])
        self.assertEqual(self.combine(a)[0][7,10,0],self.base[7,10,0])

    def test_changed_pixel_collision_and_protected_area_refused(self):
        with self.assertRaises(ValueError):
            self.combine(self.tile(8),self.tile(8))
        self.w[7,10] = 0
        with self.assertRaises(ValueError):
            self.combine(self.tile(10))

    def test_alpha_channel_limits_and_clipping(self):
        for channel in (0,3):
            info,patch = self.tile(8)
            patch[4,4,channel] -= 1
            with self.assertRaises(ValueError):
                self.combine((info,patch))
        self.base[7,8,:3] = self.original[7,8,:3]+13
        with self.assertRaises(ValueError):
            self.combine(self.tile(8))
        self.original[7,8,:3] = self.base[7,8,:3] = 252
        with self.assertRaises(ValueError):
            self.combine(self.tile(8))

    def test_run_audit_rejects_altered_coverage(self):
        with TemporaryDirectory() as tmp:
            info,data = self.tile(7)
            file = Path(tmp)/'sample.png'
            Image.fromarray(data).save(file)
            info.update(file=str(file),pixel_hash=worker.pixel_hash(data))
            out,count,peak = selective.audit.expected_face(self.base,[info])
            self.assertEqual((count,peak),(1,3))
            np.testing.assert_array_equal(out,self.combine((info,data))[0])
            info['runs'] = [[1,0,1]]
            with self.assertRaises(ValueError):
                selective.audit.expected_face(self.base,[info])
            info['pixel_hash'] = 'stale'
            with self.assertRaises(ValueError):
                selective.audit.expected_face(self.base,[info])
