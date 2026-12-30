"""Exercise the bundled worker without user files, GPU calls or saved preferences."""
from contextlib import chdir
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from changzhao.portrait import pipeline as app
from changzhao.portrait.audit import verify
from changzhao.portrait.recipe import STEPS, validate_recipe
from changzhao.run import digest

api = {'__name__': 'test'}
exec(app.assemble(), api)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        yy, xx = np.indices((270, 240))
        self.rgb = np.full((*xx.shape, 4), (165, 139, 119, 255), 'uint8')
        self.rgb[..., :3] += (xx//9)[..., None].astype('uint8')
        self.w = (np.hypot(xx-120, yy-124) < 75).astype('f')
        self.w[110:120, 100:130] = 0
        self.rgb[110:120, 100:130, 3] = 0
        self.p = np.zeros((68, 2), 'f')
        self.p[36:42], self.p[42:48] = (80, 72), (160, 72)
        self.p[8] = (120, 200)
        self.ref = dict(chosen=1, state='candidate', mesh={'reason':'verified'}, selection={},
                        masks={'other_faces':0}, pose={'eye_px':80}, quarter_turn=1,
                        roi_xyxy=[0, 0, 270, 240])
        self.src = self.root/'photo.png'
        Image.fromarray(np.rot90(self.rgb, -1)).save(self.src)
        self.evidence = self.root/'guards'
        self.evidence.mkdir()
        app.write(self.evidence/'report.json', self.ref)
        Image.fromarray(np.rot90((self.w*255).astype('uint8'), -1)).save(self.evidence/'allowed.png')
        Image.fromarray(self.rgb).save(self.evidence/'subjects.png')
        np.savez(self.evidence/'guards.npz', weights=self.w, points68=self.p,
                 other_faces=np.zeros_like(self.w, bool))
        app.write(self.evidence/'evidence.json', dict(input_sha256=digest(self.src), subject=1,
                  state='candidate', files={p.name:digest(p) for p in self.evidence.iterdir()}))

    def trial(self, steps, approval=None, inspect=False):
        folder = self.root/'round'
        result = folder/'result'
        result.mkdir(parents=True)
        ticket = self.evidence/'ticket.json'
        app.write(ticket, dict(recipe={'version':'M6.7', 'steps':steps}, approval=approval or {},
                               inspect_neck=inspect, evidence=digest(self.evidence/'evidence.json')))
        (folder/'task.py').write_text(app.assemble(), encoding='utf8')
        key, worker = digest(ticket), digest(folder/'task.py')
        app.write(folder/'round.json', dict(source=str(self.src), input_sha256=digest(self.src),
                                          script_sha256=worker, args=[str(ticket),key]))
        with chdir(result):
            api['run_pipeline'](self.src, ticket, key)
        return folder, ticket, key, worker

    def test_recipe_is_portable_without_approvals(self):
        for bad in [None, 'auto', 1, True, 0.7]:
            recipe = app.read(app.TRIAL)
            recipe['steps']['color'] = bad
            with self.assertRaises(ValueError):
                validate_recipe(recipe)
        for key in ('approval', 'neck', 'ids'):
            with self.assertRaises(ValueError):
                validate_recipe(dict(app.read(app.TRIAL), **{key:[1]}))

    def test_all_off_preserves_exact_source(self):
        args = self.trial(dict.fromkeys(STEPS, 'off'))
        report = verify(*args)
        self.assertEqual(report['state'], 'unchanged')
        self.assertTrue(all(s['state'] == 'off' for s in report['trace']))
        self.assertFalse((args[0]/'result/portrait.png').exists())

    def test_each_stage_off_and_strong(self):
        for disabled in (*STEPS, None):
            with self.subTest(disabled=disabled), TemporaryDirectory() as tmp, chdir(tmp):
                steps = dict.fromkeys(STEPS, 'strong')
                if disabled:
                    steps[disabled] = 'off'
                original = np.rot90(self.rgb, -1).copy()
                image = original.copy()
                report = api['process'](image, self.ref, self.evidence, steps, False, {})
                self.assertLessEqual(report['max_total'], 14)
                np.testing.assert_array_equal(image[..., 3], original[..., 3])
                np.testing.assert_array_equal(np.rot90(image)[self.w == 0], self.rgb[self.w == 0])
                for s in report['trace']:
                    if s['stage'] in (disabled, 'spots'):
                        self.assertEqual(s['before'], s['after'])
                        self.assertEqual(s['state'], 'off')

    def test_native_render_and_tampering(self):
        args = self.trial(app.read(app.TRIAL)['steps'])
        report = verify(*args)
        self.assertEqual(report['state'], 'candidate')
        path = args[0]/'result/portrait.png'
        with Image.open(path) as im:
            data = np.array(im)
        data[2, 2, 0] ^= 1
        Image.fromarray(data).save(path)
        with self.assertRaisesRegex(ValueError, 'Wrong native PNG'):
            verify(*args)

    def test_evidence_and_ticket_changes_abort(self):
        args = self.trial(app.read(app.TRIAL)['steps'])
        with (self.evidence/'guards.npz').open('ab') as f:
            f.write(b'changed')
        with self.assertRaisesRegex(ValueError, 'Changed protection'):
            verify(*args)
        with args[1].open('a') as f:
            f.write(' ')
        with self.assertRaisesRegex(ValueError, 'Changed ticket'):
            verify(*args)

    def test_reject_transparency_lock_and_overflow(self):
        change = np.zeros_like(self.w)
        for y, x in [(112,101),(0,0),(130,110)]:
            change.fill(0)
            change[y,x] = 15 if y == 130 else 1
            with self.assertRaises(ValueError):
                api['checked_delta'](self.rgb, self.rgb, self.w, change, 16)

    def test_neck_review_requires_matching_sample(self):
        doc = dict(approval={}, inspect_neck=True)
        report = dict(state='candidate',trace=[{'neck':{'reason':'matched'}},{}])
        self.assertEqual(app.approve(doc, report, True, None), {'neck':{'reason':'matched'}})
        for reason in ('mixed_color', 'off', 'insufficient_skin'):
            report['trace'][0]['neck']['reason'] = reason
            with self.assertRaises(ValueError):
                app.approve(doc, report, True, None)
        with self.assertRaises(ValueError):
            app.run(inputs=[self.src], neck=True)

    def test_neck_preview_cannot_tint_and_approval_is_bound(self):
        def reference(*args):
            return np.array([2.,-1.], 'f'), dict(reason='matched', mask='frozen')
        def render(approval):
            image = np.rot90(self.rgb,-1).copy()
            with TemporaryDirectory() as tmp, chdir(tmp), patch.dict(api, neck_reference=reference):
                api['process'](image, self.ref, self.evidence, app.read(app.TRIAL)['steps'], True, approval)
            delta = np.rot90(image).astype('i2')[..., :3]-self.rgb[..., :3]
            return int(np.count_nonzero(delta != delta[..., :1]))
        self.assertEqual(render({}), 0)
        self.assertGreater(render({'neck':reference()[1]}), 0)
        with self.assertRaisesRegex(ValueError, 'no longer matches'):
            render({'neck':dict(reason='matched',mask='other')})

    def test_spot_edits_require_exact_preview_and_explicit_unique_ids(self):
        y,x = np.indices((124,168))
        mask = np.exp(-((x-74)**2+(y-65)**2)/32)
        base = np.rint(np.array([185,152,131])+mask[...,None]*(8,-4,0)).astype('uint8')
        args = base, base, np.ones_like(mask, 'f'), 260, []
        def preview(selection):
            with TemporaryDirectory() as tmp, chdir(tmp):
                return api['spot_preview'](*args,selection)
        delta, previews = preview({})
        self.assertFalse(delta.any())
        self.assertEqual(len(previews),1)
        report = dict(state='candidate',spot_previews=previews,trace=[dict(before=api['pixels'](base))])
        for ids in ([0],[True],[1,1],[2]):
            with self.assertRaises(ValueError):
                app.approve(dict(approval={}),report,False,ids)
        approval = app.approve(dict(approval={}),report,False,[1])
        self.assertTrue(preview(approval)[0].any())
        with self.assertRaisesRegex(ValueError,'preview mismatch'):
            preview(dict(approval, before='changed'))

    def test_invalid_source_isolated_and_no_unverified_links(self):
        job = self.root/'job'
        (job/'work').mkdir(parents=True)
        with patch.object(app.cz.project,'create',return_value=job), self.assertRaises(ValueError):
            app.run(inputs=[self.root/'absent.png',self.root/'other.png'])
        report = json.loads((job/'work/evaluation.json').read_text('utf8'))
        self.assertEqual(report['counts'], {'failed':2})
        self.assertTrue(all(r['fallback']=='original' for r in report['rows']))
        self.assertNotIn('portrait.png', (job/'work/index.html').read_text('utf8'))
