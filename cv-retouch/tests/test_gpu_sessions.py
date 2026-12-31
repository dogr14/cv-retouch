"""Regression tests for the bounded DirectML session cache."""
from collections import OrderedDict
import unittest
from unittest.mock import patch

import changzhao  # noqa: F401 - Initialize legacy script imports.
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

    def test_missing_directml_refuses_cpu_fallback(self):
        with patch("onnxruntime.get_available_providers", return_value=["CPUExecutionProvider"]), \
             patch("onnxruntime.InferenceSession") as create, patch.object(gpu, "adapters") as devices:
            with self.assertRaisesRegex(ValueError, "DirectML unavailable"):
                gpu.run_gpu(b"model", {}, "RTX", {})
            devices.assert_not_called()
            create.assert_not_called()

    def test_requires_one_hardware_adapter(self):
        devices = ["RTX A", "RTX B", "Microsoft Basic Render Driver"]
        with patch("onnxruntime.get_available_providers", return_value=["DmlExecutionProvider"]), \
             patch("onnxruntime.InferenceSession") as create, patch.object(gpu, "adapters", return_value=devices):
            for name in ("", "RTX", "Microsoft Basic", "missing"):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Select one hardware GPU"):
                    gpu.run_gpu(b"model", {}, name, {})
            create.assert_not_called()
