"""Check the assembled worker, browser and full suite in that order."""
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from unittest.mock import patch

import numpy as np
import changzhao
from PIL import Image

from changzhao import workbench as web
import style_m13
import portrait_masks
from pearl_core import BODY, FACE


def synthetic_inference(image, gpu, *, fine=True):
    """Match the geometry in test_pearl_m13 without requiring model weights."""
    ids = np.full((1024, 1024), BODY, np.uint8)
    ids[:520] = FACE
    ids[:, 900:] = 4
    points = np.tile([.5, .4], (68, 1))
    points[[0, 16, 36, 39, 42, 45]] = [[.2, .4], [.8, .4], [.3, .35], [.42, .35], [.58, .35], [.7, .35]]
    maps = style_m13.local_maps(ids, np.full_like(ids, 255), points, "detail")
    return maps, points.tolist(), "detail", {"segmentation": portrait_masks.VERSION}


@patch.object(style_m13, "infer", synthetic_inference)
def smoke():
    with tempfile.TemporaryDirectory() as folder, web.bind_server(0, True) as server:
        root = Path(folder)
        image = root / "fixture.png"
        Image.new("RGB", (640, 480), (218, 172, 155)).save(image)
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
    print("[Worker] Checking assembled source", flush=True)
    from changzhao.portrait.pipeline import assemble
    subprocess.run([sys.executable, "-m", "ruff", "check", "--select", "F821", "-"],
                   input=assemble().encode("utf8"), check=True)
    print("[Edge] Importing a synthetic photo", flush=True)
    smoke()
    print("[Regression] Starting isolated test discovery", flush=True)
    suite = Path(__file__).with_name("coverage_suite.py")
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(suite)])
    raise SystemExit(result.returncode)
