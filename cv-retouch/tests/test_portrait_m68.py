"""Synthetic M6.8 decisions, input protection, pairing and replay safeguards."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from changzhao.portrait import adaptive, compare, pipeline, review
from changzhao.portrait.recipe import STEPS


def sample(**overrides):
    values = dict(eye_px=110, detector=.94, pose=.96, presence=12, anchor_ratio=.45,
                  usable=.55, y10=130, y50=176, y90=199, y97=205, texture=.8,
                  side_y=7, side_color=3, pigment_ratio=.01, color_spread=7)
    values.update(overrides)
    return values


def levels(**changes):
    return adaptive.decide(sample(**changes))['recipe']['steps']


class DecisionTests(unittest.TestCase):
    def test_deterministic_explanations_cover_six_stages(self):
        decision = adaptive.decide(sample())
        self.assertEqual(decision, adaptive.decide(sample()))
        self.assertEqual(decision['action'], 'trial')
        self.assertEqual(set(decision['reasons']), set(STEPS))
        self.assertEqual(tuple(levels()), STEPS)
        self.assertTrue(all(decision['reasons'].values()))
        self.assertNotIn('approval', decision)
        self.assertNotIn('spots', levels())

    def test_skip_does_not_load_original(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipeline.write(root/'report.json', dict(state='skip_mask'))
            self.assertIsNone(adaptive.analyze(root/'missing.png', root))
        decision = adaptive.decide(None, 'skip_mask')
        self.assertEqual(decision['action'], 'skip')
        self.assertEqual(set(decision['recipe']['steps'].values()), {'off'})
        self.assertIn('皮肤不足', review.explanation(decision))
        with self.assertRaises(ValueError):
            adaptive.decide(None)

    def test_confidence_and_extreme_exposure_send_to_review(self):
        for changes in (dict(detector=.83), dict(pose=.84), dict(presence=1),
                        dict(anchor_ratio=.9), dict(usable=.21),
                        dict(y10=230, y50=240, y90=244, y97=245, texture=.1),
                        dict(y10=25, y50=42, y90=55, y97=60)):
            with self.subTest(changes=changes):
                self.assertEqual(adaptive.decide(sample(**changes))['action'], 'review')
                self.assertEqual(set(levels(**changes).values()), {'off'})
        self.assertEqual(levels(detector=.86)['skin'], 'off')

    def test_small_faces_and_smooth_highlights(self):
        for m in (sample(eye_px=48), sample(eye_px=61, y50=188),
                  sample(y50=212, y90=220, y97=230, texture=.4)):
            self.assertEqual(adaptive.decide(m)['action'], 'keep')
        self.assertEqual(levels(eye_px=70)['skin'], 'off')
        self.assertEqual(levels(eye_px=160)['recovery'], 'off')
        self.assertEqual(levels(texture=2)['skin'], 'light')
        self.assertEqual(levels(y97=225)['finish'], 'off')
        m = sample(y50=202, y90=208, y97=214, texture=.4)
        kept = adaptive.decide(m)
        self.assertEqual(kept['action'], 'keep')
        self.assertGreater(len(set(kept['reasons'].values())), 1)

    def test_mixed_light_and_pigment_limit_color(self):
        self.assertEqual(levels()['color'], 'light')
        for params in (dict(pigment_ratio=.05), dict(color_spread=12), dict(side_color=10),
                       dict(side_color=None, side_y=None)):
            self.assertEqual(levels(**params)['color'], 'off')
        self.assertEqual(levels(side_color=12)['sculpt'], 'off')
        self.assertEqual(levels(side_y=None, side_color=None)['sculpt'], 'light')
        self.assertEqual(levels(y10=170, y90=181)['sculpt'], 'off')

    def test_finish_respects_deep_shadows_and_makeup(self):
        self.assertEqual(levels(y50=150)['finish'], 'strong')
        self.assertEqual(levels(y50=150, y10=70)['finish'], 'balanced')
        self.assertEqual(levels(y50=150, pigment_ratio=.1)['finish'], 'balanced')
        self.assertEqual(levels(y50=150, side_color=13)['finish'], 'light')
        self.assertEqual(levels(y50=150, eye_px=72)['finish'], 'light')


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.face = np.full((90, 130, 4), [150, 140, 115, 255], dtype='uint8')
        self.face[:, 65:, :3] += 30
        self.face[30:40, 10:20, 3] = 0
        self.weight = np.ones(self.face.shape[:2], 'f')
        self.weight[50:60, 100:120] = 0
        self.points = np.zeros((68, 2), 'f')
        self.points[36:42], self.points[42:48] = (25, 30), (105, 30)
        self.ref = dict(state='candidate', roi_xyxy=[0, 0, 90, 130], quarter_turn=1,
                        chosen=2, subjects=[dict(id=2, score=.95, eligible=True)],
                        mesh=dict(reason='verified', anchor_errors_eye_units=[.1]*5, presence_logit=9),
                        pose=dict(score=.98, eye_px=80), masks=dict(pigment=200),
                        detail_cues=dict(skin_pixels=11400))

    def measure(self):
        return adaptive.measure(self.face, self.weight, self.points, self.ref)

    def test_locked_and_transparent_pixels_cannot_bias_measurements(self):
        before = self.measure()
        self.assertEqual(before['side_y'], 30)
        self.assertEqual(before['side_color'], 0)
        self.face[self.weight == 0, :3] = 255
        self.face[self.face[..., 3] == 0, :3] = 0
        self.assertEqual(self.measure(), before)

    def test_rotation_and_guard_overlap(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipeline.write(root/'report.json', self.ref)
            Image.fromarray(np.rot90(self.face, -1)).save(root/'image.png')
            for bad in (False, True):
                guard = self.weight == 0
                guard[0, 0] = bad
                np.savez(root/'guards.npz', weights=self.weight, points68=self.points, pigment=guard)
                if bad:
                    with self.assertRaisesRegex(ValueError, 'overlaps'):
                        adaptive.analyze(root/'image.png', root)
                else:
                    self.assertEqual(adaptive.analyze(root/'image.png', root), self.measure())

    def test_one_sided_and_invalid_inputs(self):
        self.weight[:, 60:] = 0
        self.assertIsNone(self.measure()['side_y'])
        self.assertIsNone(self.measure()['side_color'])
        self.ref['pose']['eye_px'] = 25
        with self.assertRaises(ValueError):
            self.measure()
        self.weight[0, 0] = np.nan
        with self.assertRaises(ValueError):
            self.measure()


class TrialTests(unittest.TestCase):
    def test_reject_mixed_strategies(self):
        for args in (dict(inputs=['x'], recipe=compare.BALANCED), dict(replay='x'),
                     dict(review='x', row=1, spots=[1])):
            with self.assertRaises(ValueError):
                pipeline.run(adaptive=True, **args)

    def test_line_endings_are_portable_but_planner_changes_are_detected(self):
        with TemporaryDirectory() as tmp, patch.object(pipeline, 'PLANNER', Path(tmp)/'policy.py'):
            pipeline.PLANNER.write_bytes(b'a\r\nb\r\n')
            policy = pipeline.planner_policy()
            pipeline.PLANNER.write_bytes(b'a\nb\n')
            self.assertEqual(policy, pipeline.planner_policy())
            pipeline.PLANNER.write_bytes(b'a\nc\n')
            self.assertNotEqual(policy, pipeline.planner_policy())

    def test_different_protection_subject_or_source_cannot_be_paired(self):
        row = dict(input_sha256='photo', subject=2, state='candidate', sha256='proof')
        compare.match(row, row.copy())
        for key in row:
            with self.assertRaisesRegex(ValueError, 'Different'):
                compare.match(row, dict(row, **{key: None}))

    def test_scope_omits_skips_and_counts_original_as_zero(self):
        rows = [dict(number=1, decision=dict(action='skip'))]
        for i, n in enumerate((0, 8, 7), 2):
            rows.append(dict(number=i, balanced=dict(changed=7), adaptive=dict(changed=n),
                             different_pixels=9))
        self.assertEqual(compare.summarize(rows), dict(pairs=3, smaller=[2], larger=[3], equal=1))

    def test_mixed_strength_trial_is_not_a_balanced_baseline(self):
        config = pipeline.ROOT/'config/portrait_m67_balanced.json'
        self.assertEqual(pipeline.read(config), compare.BALANCED)
        self.assertNotEqual(pipeline.read(pipeline.TRIAL), compare.BALANCED)
        data = dict(worker='same', version='M6.8')
        inputs = [(None, [1], data), (pipeline.TRIAL.parent, [1], dict(data, version='M6.7'))]
        with patch.object(compare, 'previous_samples', side_effect=inputs), \
                patch.object(compare, 'read', return_value=pipeline.read(pipeline.TRIAL)), \
                self.assertRaisesRegex(ValueError, 'all six stages'):
            compare.compare('new', 'old')

    def test_comparison_counts_final_pixels_including_cancellation(self):
        report = dict(patch=[1, 1, 5, 4], changed=0)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'layers.npz'
            np.savez(path)
            self.assertFalse(compare.delta(path.parent, report).any())
            step = np.ones((3, 4, 3), dtype='i1')
            np.savez(path, skin=step, finish=-step)
            self.assertFalse(compare.delta(path.parent, report).any())
            np.savez(path, skin=step)
            with self.assertRaises(ValueError):
                compare.delta(path.parent, report)
            self.assertTrue(np.array_equal(compare.delta(path.parent, dict(report, changed=12)), step))

    def test_card_never_injects_names_or_reasons(self):
        decision = adaptive.decide(None, 'skip_mask')
        decision['reason'] = '<bad>'
        record = dict(state='skip_mask')
        html = compare.card(dict(number=1, source='<name>.jpg', subject=2, adaptive=record,
                                 balanced=record, decision=decision))
        self.assertNotIn('<name>', html)
        self.assertIn('&lt;bad&gt;', html)
        self.assertNotIn('<img', html)
