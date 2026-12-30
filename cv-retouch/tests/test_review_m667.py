"""Offline review must preserve the source, identity, reference level and native pixels."""
import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

spec = importlib.util.spec_from_file_location(
    'review_m667', Path(__file__).resolve().parents[1]/'examples/review_m667.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.image = np.arange(9*13*4, dtype=np.uint8).reshape(9, 13, 4)
        self.image[..., 3] = 255
        self.box = [1, 2, 7, 6]

    def test_rotated_boxes_preserve_exact_native_crops(self):
        for turn in (-1, 0, 1, 2):
            x, y, r, b = review.oriented_box(self.image.shape, self.box, turn)
            np.testing.assert_array_equal(np.rot90(self.image, turn)[y:b, x:r],
                                          np.rot90(self.image[2:6, 1:7], turn))
        with self.assertRaises(ValueError):
            review.oriented_box(self.image.shape, [-1, 0, 4, 5], 1)

    def test_changed_alpha_outside_and_hash_are_rejected(self):
        for point in [(1, 1, 0), (6, 1, 0), (3, 0, 1), (3, 7, 2), (3, 2, 3)]:
            changed = self.image.copy()
            changed[point] ^= 1
            path = self.work/'test.png'
            review.save_png(path, changed)
            with self.assertRaises(ValueError):
                review.verify_crop(path, self.image, self.box, hashlib.sha256(changed).hexdigest())
        review.save_png(path, self.image)
        with self.assertRaisesRegex(ValueError, 'Changed PNG'):
            review.verify_crop(path, self.image, self.box, 'bad hash')

    def test_reference_is_matched_for_skin_and_balanced_for_later_stages(self):
        self.assertEqual(review.baseline('M6.6', 'light'), 'original')
        self.assertEqual(review.baseline('M6.6.1', 'strong'), 'M6.6/strong')
        self.assertEqual(review.baseline('M6.6.3', 'light'), 'M6.6.1/balanced')
        self.assertEqual(review.baseline('M6.6.6', 'strong'), 'M6.6.5/balanced')

    def test_fallback_masks_and_missing_outputs(self):
        name = '001-skin1'
        sample = dict(subject=2, input_sha256='abc', state='candidate')
        chain = {}
        base = self.image.copy()
        for i, stage in enumerate(review.STAGES):
            work = self.work/stage
            result = work/name/'result'
            result.mkdir(parents=True)
            (result.parent/'round.json').write_text(json.dumps(sample))
            ticket = work/f'ticket-{name}.json'
            ticket.write_text('{}')
            report = dict(round=name, subject=2, chosen=2, version=stage, roi_xyxy=self.box,
                          quarter_turn=1, neck={'reason': 'disabled'}, levels={})
            for n, level in enumerate(review.LEVELS):
                after = base.copy()
                if i != 4:
                    after[2, 1, 0] += 1+n
                key = 'editorial' if i == 5 and n == 2 else level
                report['levels'][key] = dict(pixel_hash=hashlib.sha256(after).hexdigest(),
                                              changed=int(i != 4), dodge=1, burn=0)
                if i != 4:
                    review.save_png(result/f'portrait_{key}.png', after)
                if n == 1:
                    balanced = after
            base = balanced
            (result/'report.json').write_text(json.dumps(report))
            rec = dict(round=name, ticket=review.digest(ticket))
            if i < 2:
                rec['report'] = report
            chain[stage] = work, {name: rec}
        args = chain, name, sample, self.image, self.work, self.box, 1
        variants, reason = review.variants(*args)
        self.assertEqual(reason, 'disabled')
        self.assertEqual(len(variants), 18)
        fallback = variants['M6.6.5/light']
        self.assertIsNone(fallback['mask'])
        self.assertEqual(fallback['tile'], variants['M6.6.4/balanced']['tile'])
        with Image.open(self.work/variants['M6.6.6/strong']['mask']) as im:
            self.assertEqual(np.count_nonzero(np.array(im)[..., 3]), 1)
        (result/'portrait_editorial.png').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing variant'):
            review.variants(*args)

    def test_skip_only_build_retains_subject_and_reason_without_candidates(self):
        name = '001-skin1'
        src = self.work/'source.png'
        review.save_png(src, self.image)
        sample = dict(subject=None, source=str(src), input_sha256=review.digest(src),
                      state='skip_selection', group='test')
        row = dict(sample, report=dict(chosen=None, selection={'reason':'ambiguous_faces'}))
        chain = {'M6.6.1': (self.work, {name:row})}
        (self.work/'evaluation.json').write_text('{}')
        (self.work/'work').mkdir()
        with patch.object(review, 'load_chain', return_value=(chain, [(name, sample)])), \
                patch.object(review.cz.project, 'create', return_value=self.work):
            review.build(self.work, {})
        data = json.loads((self.work/'work/manifest.json').read_text('utf8'))
        self.assertEqual(len(data['rows']), 1)
        self.assertEqual(data['rows'][0]['state'], 'skip_selection')
        self.assertIsNone(data['rows'][0]['subject'])
        self.assertFalse(data['rows'][0]['variants'])
        self.assertEqual(review.digest(src), sample['input_sha256'])
