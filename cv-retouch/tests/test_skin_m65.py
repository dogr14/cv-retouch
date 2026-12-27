import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np


def load(name):
    path = Path(__file__).resolve().parents[1]/'examples'/(name+'.py')
    spec = importlib.util.spec_from_file_location(name,path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class SkinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = {'__name__':'test'}
        exec(load('batch_m65').assemble(),cls.fx)
        cls.audit = load('audit_m65')

    def setUp(self):
        y,x = np.indices((135,160),dtype='f')
        self.weights = np.clip((48.-np.hypot(x-80,y-65))/9,0,1)
        self.p = np.zeros((68,2))
        self.p[36:42] = (54,36)
        self.p[42:48] = (106,36)
        self.p[8] = (80,112)
        self.rgb = np.full((135,160,3),[185,151,133],np.uint8)
        self.rgb[47:65,64:78] -= 10

    def plan(self,image):
        return self.fx['skin_plan'](image,self.weights,52,self.p)[0]

    def test_delta_monotonic_and_protected(self):
        image = np.dstack((self.rgb,np.where(self.weights>0,255,95).astype('uint8')))
        fields = self.plan(self.rgb)
        previous = np.zeros_like(self.weights)
        self.assertGreater(fields['peak'][49:60,64:78].mean(),0)
        outputs = set()
        for strength in self.fx['STRENGTHS'].values():
            current = self.fx['render_skin'](image,fields['peak'],strength)
            diff = self.audit.validate_delta(image,current,self.weights>0)
            self.assertTrue((np.abs(diff)>=previous).all())
            previous = np.abs(diff)
            outputs.add(current.tobytes())
        self.assertEqual(len(outputs),3)
        self.assertTrue(np.array_equal(image[...,:3],self.rgb))

    def test_masked_frequency_does_not_absorb_paint(self):
        a = self.rgb.copy()
        b = a.copy()
        b[self.weights==0] = (255,0,63)
        delta = self.fx['frequency_delta']
        np.testing.assert_allclose(delta(a,self.weights,52,{}),delta(b,self.weights,52,{}))

    def test_uniform_skin_is_unchanged(self):
        original = np.full_like(self.rgb, 160)
        peak = self.plan(original)['peak']
        np.testing.assert_array_equal(self.fx['render_skin'](original,peak,1.),original)

    def test_bad_input_or_range_refused(self):
        render = self.fx['render_skin']
        for value in (15.,-15.,float('nan')):
            with self.assertRaises(ValueError):
                render(self.rgb,np.full_like(self.weights,value),.73)
        with self.assertRaises(ValueError):
            render(np.full_like(self.rgb,254),self.weights,1)
        self.weights[32,32]=np.nan
        with self.assertRaises(ValueError):
            self.plan(self.rgb)

    def test_independent_audit_rejects_wrong_pixels(self):
        src = np.dstack((self.rgb,np.full_like(self.rgb[...,0],255)))
        for i,j,k in [(0,0,slice(0,3)),(50,70,3),(50,70,0)]:
            out = src.copy()
            out[i,j,k] -= 2
            with self.assertRaises(ValueError):
                self.audit.validate_delta(src,out,self.weights>0)

    def test_invalid_manifest_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'evidence.json'
            path.write_text('{}')
            with self.assertRaises(ValueError):
                self.fx['load_protection'](path,path,'0'*64)


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = load('review_m65')
        cls.compare = load('compare_m65')

    def test_no_candidates_is_not_a_zero_measurement(self):
        stats = self.compare.summarize([])
        self.assertEqual(stats['count'],0)
        self.assertIsNone(stats['levels']['strong']['texture_ratio'])
        self.assertIsNone(stats['levels']['m643']['max_delta'])

    def test_localization_uses_upright_patch_offset(self):
        report = dict(spots=dict(regions=1),patch_xyxy=[100,50,111,57])
        with TemporaryDirectory() as temp:
            result = Path(temp)
            confidence = np.zeros((7,11),'f')
            confidence[2,8] = .51
            np.savez(result/'corrections.npz',confidence=confidence)
            self.assertEqual(self.review.strongest_spot(report,result),dict(count=1,x=108,y=52))
            report['patch_xyxy'][0] += 1
            with self.assertRaises(ValueError):
                self.review.strongest_spot(report,result)

    def test_review_refuses_missing_audit_and_stale_comparison(self):
        with TemporaryDirectory() as temp:
            work = Path(temp)
            (work/'evaluation.json').write_text('{"rows":[]}',encoding='utf8')
            with self.assertRaisesRegex(ValueError,'Audit failed'):
                self.review.review_data(work)
            (work/'evaluation.json').write_text('{"ok":true, "rows":[]}',encoding='utf8')
            (work/'comparison.json').write_text('{"evaluation_sha256":"stale"}',encoding='utf8')
            with self.assertRaisesRegex(ValueError,'Rebuild comparison'):
                self.review.review_data(work)

    def test_skip_only_review_and_unsafe_filename(self):
        with TemporaryDirectory() as temp:
            job = Path(temp)
            folder = job/'work/001-skin1/result'
            folder.mkdir(parents=True)
            (folder/'subjects.png').touch()
            row = dict(round='001-skin1',state='skip_selection',report=dict(chosen=None),
                       group='single',input_sha256='a'*64,source='image</script>.png')
            (job/'work/evaluation.json').write_text(json.dumps(dict(ok=True,rows=[row])),'utf8')
            page = self.review.generate(job).read_text('utf8')
            self.assertNotIn(row['source'],page)
            self.assertIn(r'image\u003c/script\u003e.png',page)
