"""Regression tests for the bounded DirectML session cache."""
from collections import OrderedDict
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import segment_gpu as gpu


class SessionTests(unittest.TestCase):
    def test_cache_hit_and_failure_evict(self):
        class FakeSession:
            def run(self,outputs,inputs):
                if inputs.get("fail"):
                    raise RuntimeError("device error")
                return [inputs["x"]]
        key=(0,"RTX",gpu.hashlib.sha256(b"model").digest(),())
        cache=OrderedDict([(key,(FakeSession(),3))])
        with patch.object(gpu,"_sessions",cache),patch.object(gpu,"adapters",return_value=["RTX"]), \
             patch("onnxruntime.get_available_providers",return_value=["DmlExecutionProvider"]):
            output,report=gpu.run_gpu(b"model",{"x":42},"RTX",{},reuse=True)
            self.assertEqual(output,[42])
            self.assertTrue(report["session_reused"])
            self.assertEqual(report["initial_gpu_events"],3)
            with self.assertRaises(RuntimeError):
                gpu.run_gpu(b"model",{"fail":True},"RTX",{},reuse=True)
            self.assertFalse(cache)
