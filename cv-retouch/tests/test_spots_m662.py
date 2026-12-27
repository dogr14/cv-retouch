"""Controlled color, local selection, and adversarial checks for M6.6.2."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np


spec = importlib.util.spec_from_file_location(
    'audit_m662', Path(__file__).resolve().parents[1]/'examples/audit_m662.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
api = audit.code_api()


class SpotColorTests(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((124, 168))
        self.base = np.full((*self.x.shape, 3), [185, 152, 131], np.uint8)
        self.w = np.ones(self.x.shape, 'f')

    def patch(self, color, width=4):
        mask = np.exp(-((self.x-74)**2+(self.y-65)**2)/(2*width**2))
        return np.rint(self.base+mask[..., None]*color).astype('uint8')

    def detect(self, image, prior=()):
        return api['detect'](image, self.w, 260, prior)

    def test_isoluminant_and_warm_shadow_on_directional_light(self):
        self.base += (self.x//5)[..., None].astype('uint8')
        for color, kind in [((8, -4, 0), 'redness'), ((-5, -17, -19), 'warm_shadow')]:
            with self.subTest(kind=kind):
                image = self.patch(color)
                p, = self.detect(image)
                self.assertEqual(p['kind'], kind)
                area = api['area_for'](p)
                before = image[area]
                plan = api['correction'](before, before, self.w[area], p)
                prev = 0
                error = np.abs(before.astype('f')-self.base[area]).sum()
                for level in audit.levels:
                    tile = api['render'](before, plan, level)
                    prev, info = audit.validate(before, before, tile, self.w[area], p, prev)
                    self.assertGreater(info['changed'], 0)
                    current = np.abs(tile.astype('f')-self.base[area]).sum()
                    self.assertLess(current, error)
                    error = current

    def test_no_paint_mole_glint_line_or_lock(self):
        line = self.base.copy()
        line[:, 72:76] = [186, 139, 125]
        glint = self.patch((8, -4, 0))
        glint[66, 77] = 255
        for image in (self.base, self.patch((-50, -50, -50)), self.patch((32, -22, -5)),
                      self.patch((-32, -49, -48)), line, glint):
            self.assertEqual(self.detect(image), [])
        self.w[65, 74] = 0
        self.assertEqual(self.detect(self.patch((8, -4, 0))), [])

    def test_previous_points_keep_identity_and_are_not_duplicated(self):
        p = dict(x=74, y=65, radius=7, applied=False)
        image = self.patch((8, -4, 0))
        mark, = self.detect(image, [p])
        self.assertEqual((mark['prior_id'], mark['kind']), (1, 'redness'))
        self.assertFalse(self.detect(image, [dict(p, applied=True)]))
        neutral, = self.detect(self.patch((-8, -8, -8)), [p])
        self.assertEqual(neutral['kind'], 'prior_review')

    def test_preserves_alternating_pores_and_original_budget(self):
        p = dict(radius=7, kind='warm_shadow', x=74, y=65)
        area = api['area_for'](p)
        tile = self.patch((-5, -17, -19))[area].copy()
        tile[::2, ::2] -= 4
        base = tile.copy()
        base[14, 14] += 13
        plan = api['correction'](tile, base, self.w[area], p)
        out = api['render'](base, plan, 'strong')
        audit.validate(tile, base, out, self.w[area], p, 0)
        before = base[12, 13].astype('f')-base[12, 12]
        after = out[12, 13].astype('f')-out[12, 12]
        self.assertLessEqual(np.abs(before-after).max(), 1)
        for bad in (0., np.nan, .15):
            w = self.w[area].copy()
            w[1, 1] = bad
            with self.assertRaises(ValueError):
                api['correction'](tile, base, w, p)
        alpha = np.full(tile.shape[:2], 255, np.uint8)
        alpha[0, 0] = 23
        rgba = np.dstack((tile, alpha))
        with self.assertRaises(ValueError):
            api['correction'](rgba, rgba, self.w[area], p)

    def test_order_range_overlap_and_ids(self):
        for ids in ([], [1, 1], [0], [True], [-1], [2]):
            with self.assertRaises(ValueError):
                api['select_ids'](ids, 1)
        region = np.s_[1:10, 1:10]
        tile = self.base[region].copy()
        tile[4, 4] += 2
        with self.assertRaises(ValueError):
            api['compose'](self.base, [(region, tile), (region, tile)])
        with self.assertRaises(ValueError):
            audit.validate(self.base[region], self.base[region], tile, self.w[region],
                           dict(radius=2, kind='prior_review'), 3)
        tile[0, 0] += 1
        with self.assertRaises(ValueError):
            audit.validate(self.base[region], self.base[region], tile, self.w[region],
                           dict(radius=2, kind='prior_review'), 0)

    def test_opaque_selection_inside_rotated_rgba(self):
        for turn in (0, 1, 2, -1):
            full = np.zeros((33, 49, 4), np.uint8)
            report = dict(quarter_turn=turn, roi_xyxy=[5, 4, 30, 23])
            full[4:23, 5:30] = [146, 133, 128, 255]
            face = np.rot90(full[4:23, 5:30], turn).copy()
            face[3, 7, 1] += 1
            output = api['native'](full, report, face)
            np.testing.assert_array_equal(np.rot90(output[4:23, 5:30], turn), face)
            np.testing.assert_array_equal(output[..., 3], full[..., 3])
            self.assertEqual(np.count_nonzero(output != full), 1)

    def test_changed_digest_fails_before_decoding(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'ticket.json'
            path.write_text('{}', 'utf8')
            key = api['digest'](path)
            path.write_text('changed', 'utf8')
            with self.assertRaisesRegex(ValueError, 'Ticket changed'):
                api['load_ticket'](path, path, key)
