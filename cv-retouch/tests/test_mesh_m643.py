"""Synthetic aligned faces. No GPU, model download, or real photograph required."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import numpy as np

spec = importlib.util.spec_from_file_location(
    "mesh_m643", Path(__file__).resolve().parents[1]/"examples/mesh_m643.py")
mesh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mesh)


class MeshTests(unittest.TestCase):
    def setUp(self):
        self.roi = np.zeros((320, 320, 4), np.uint8)
        self.p = p = np.full((68, 2), 160.)
        self.xy = xy = np.full((478, 2), 160.)

        def oval(ids, x, y, rx, ry):
            angles = np.arange(len(ids))*2*np.pi/len(ids)
            xy[ids] = np.column_stack((x+rx*np.sin(angles), y-ry*np.cos(angles)))

        oval(mesh._M643_OVAL, 160, 160, 96, 120)
        oval(mesh._M643_LIPS, 160, 212, 25, 8)
        for i, x in enumerate([120, 200]):
            p[36+6*i:42+6*i] = x,125
            oval(mesh._M643_EYES[i], x,125,17,6)
            oval(mesh._M643_BROWS[i], x,95,20,3)
            oval(list(range(468+5*i,473+5*i)), x,125,4,4)
        p[8] = xy[152]
        p[48],p[54] = [135,212],[185,212]
        p[0],p[16] = [65,160],[255,160]
        weights = Path(__file__)
        self.model = dict(local_file=weights.name,
                          sha256=hashlib.sha256(weights.read_bytes()).hexdigest())
        self.infer = Mock(return_value=(xy, 2., dict(provider='DmlExecutionProvider')))
        engine = SimpleNamespace(MODEL=self.model, MODELS=weights.parent, mesh=self.infer)
        modules = patch.dict(sys.modules, jaw_mesh=engine)
        modules.start()
        self.addCleanup(modules.stop)
        self.meta = {}

    def run_mesh(self):
        return mesh.mesh_regions(self.roi, self.p, self.meta)

    def test_lock_coverage(self):
        xy, locks = self.run_mesh()
        self.assertEqual(xy.shape, (478,2))
        self.assertEqual(set(locks), {'brows','eyes','irises','nose','lips','boundary'})
        for key, ids in [('eyes', mesh._M643_EYES[0]+mesh._M643_EYES[1]),
                         ('brows',mesh._M643_BROWS[0]+mesh._M643_BROWS[1]),
                         ('irises',list(range(468,478))), ('nose',mesh._M643_NOSE),
                         ('lips',mesh._M643_LIPS), ('boundary',mesh._M643_OVAL)]:
            mask = locks[key]
            self.assertEqual(mask.dtype, np.bool_)
            self.assertEqual(mask.shape, self.roi.shape[:2])
            x,y = np.rint(xy[ids]).astype(int).T
            self.assertTrue(mask[y,x].all(), key)
        self.assertTrue(locks['boundary'][0,0])
        self.assertFalse(locks['eyes'][125,160])
        self.assertTrue(locks['eyes'][136,120])
        self.assertFalse(any(mask[168,105] for mask in locks.values()))
        json.dumps(self.meta, allow_nan=False)

    def test_pose_failure_short_circuits(self):
        self.p[45] = self.p[36]
        self.assertIsNone(self.run_mesh())
        self.infer.assert_not_called()

    def test_mismatched_face(self):
        self.xy[:,0] += 38
        self.assertIsNone(self.run_mesh())
        self.assertEqual(self.meta['mesh']['reason'], 'pose_mismatch')

    def test_bad_presence(self):
        self.infer.return_value = self.xy, -1., dict(provider='DmlExecutionProvider')
        self.assertIsNone(self.run_mesh())
        self.assertEqual(self.meta['mesh']['reason'], 'weak_presence')

    def test_cpu_and_bad_hash_are_fatal(self):
        self.infer.return_value = self.xy, 2., dict(provider='CPUExecutionProvider')
        with self.assertRaises(RuntimeError):
            self.run_mesh()
        self.model['sha256'] = 'bad'
        with self.assertRaises(ValueError):
            self.run_mesh()
        self.infer.assert_called_once()
