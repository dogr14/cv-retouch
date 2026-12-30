"""Preserve review_web.proxy output and errors across extraction."""
import hashlib
from io import BytesIO
import unittest

import numpy as np
from PIL import Image

import changzhao
import review_web


class PreviewTests(unittest.TestCase):
    def test_transparent_thumbnail(self):
        self.assertIn("preview", changzhao.tools())
        frame = np.arange(24 * 36 * 4, dtype=np.uint8).reshape(24, 36, 4)
        original = frame.copy()
        buf = BytesIO()
        review_web.proxy(frame, buf, 17)
        with Image.open(buf) as result:
            self.assertEqual((result.format, result.mode, result.size), ("JPEG", "RGB", (17, 11)))
            self.assertEqual(hashlib.sha256(result.tobytes()).hexdigest(),
                             "3a680ded0b26acae90238d2ace8975dd3db6583427fcbe73dcb0067e2630c369")
        np.testing.assert_array_equal(original, frame)

    def test_bad_frame_and_closed_output(self):
        with self.assertRaises(TypeError):
            review_web.proxy(np.zeros((5, 5, 6), dtype=np.uint8), BytesIO(), 4)
        output = BytesIO()
        output.close()
        with self.assertRaises(ValueError):
            review_web.proxy(np.zeros((5, 5, 3), dtype=np.uint8), output, 4)
