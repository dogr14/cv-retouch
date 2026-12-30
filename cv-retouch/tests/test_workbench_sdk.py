"""The installed SDK must expose one set of workbench classes."""
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class WorkbenchImports(unittest.TestCase):
    def test_isolated_checkout_import(self):
        code = """
import sys
import changzhao
assert 'review_web' not in sys.modules
from changzhao import workbench
import review_web
for name in workbench.__all__:
    assert getattr(workbench, name) is getattr(review_web, name), name
"""
        with TemporaryDirectory() as cwd:
            subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=cwd, check=True, timeout=45)
