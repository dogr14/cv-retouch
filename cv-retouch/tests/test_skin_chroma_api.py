"""Confirm both public and historical paths use the frozen kernels."""
import unittest
import numpy as np

from changzhao.portrait import chroma_m665, pipeline, skin_chroma


class SkinChromaTests(unittest.TestCase):
    def test_legacy_strength_replay(self):
        self.assertIs(skin_chroma.plan_correction, chroma_m665.chroma665)
        self.assertIs(skin_chroma.channel_shift, chroma_m665.shift665)
        worker = {"__name__": "replay"}
        exec(pipeline.assemble(), worker)
        plan = np.array([[[1, 2], [6, 3]], [[4, 2], [0, 0]]], dtype=np.float32)
        for strength in worker["STRENGTH"].values():
            if strength:
                np.testing.assert_array_equal(
                    worker["shift665"](plan, strength), skin_chroma.channel_shift(plan, strength)
                )
