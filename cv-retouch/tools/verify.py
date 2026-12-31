"""Check the assembled worker, browser and full suite in that order."""
import runpy
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from unittest.mock import patch

import changzhao
from PIL import Image

from changzhao import workbench as web
import style_m13

# The isolated interpreter deliberately omits tests/ from its search path.
fixture = Path(__file__).resolve().parents[1] / "tests" / "synthetic_portrait.py"
synthetic_inference = runpy.run_path(str(fixture))["synthetic_inference"]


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
