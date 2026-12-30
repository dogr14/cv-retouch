"""Execute every discovered unit test and exercise a temporary loopback workspace."""
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import changzhao
from PIL import Image

import review_web as web


def smoke():
    with tempfile.TemporaryDirectory() as folder, web.bind_server(0, True) as server:
        root = Path(folder)
        image = root / "fixture.png"
        Image.new("RGB", (640, 480), (82, 118, 136)).save(image)
        server.desk = web.Desk(root / "empty")
        key = "7" * 32
        desk = web.Desk(root / "test", project=key)
        desk.boot()
        server.projects[key] = desk
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            web.self_check(server.server_port)
            url = f"http://127.0.0.1:{server.server_port}/p/{key}/"
            subprocess.run(["node", "tools/smoke.cjs", url, str(image)], check=True, timeout=90)
            if len(desk.items) != 1:
                raise RuntimeError("Expected one synthetic photo")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    if not changzhao.tools():
        raise SystemExit("Empty SDK")
    from changzhao.portrait.pipeline import assemble
    subprocess.run([sys.executable, "-m", "ruff", "check", "--select", "F821", "-"],
                   input=assemble().encode("utf8"), check=True)
    suite = unittest.defaultTestLoader.discover("tests")
    if not suite.countTestCases():
        raise SystemExit("Empty test discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit("Unexpected failure or skip")
    smoke()
