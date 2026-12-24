"""Edge integration with read-only frozen DSC_2692 and a disposable synthetic DNG."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

from check_develop import portrait_dng
from unittest.mock import patch
import raw_develop
from project_paths import CHECKS,INPUTS,PROCESSED
import review_web as web


def run():
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp,web.bind_server(0,False) as server:
        root=Path(tmp)
        path=root/"sample.dng"
        portrait_dng(path)
        desk=web.Desk(root/"work")
        src=INPUTS/"DSC_2692.png"
        key=web.metadata(src)[0]["sha256"][:24]
        frozen=PROCESSED/"review-local/refined/m1.7.1"/key
        desk.add(src,frozen/"base",frozen/"detail/recipe.json",src.name)
        desk.items[key]["fine"]=True
        server.desk=desk
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            env=dict(os.environ,NODE_PATH=os.environ.get("NODE_PATH",str(CHECKS/"m24-browser/node_modules")))
            with patch.object(raw_develop,"ROOT",root/"cache"):
                subprocess.run(["node","tests/check_media_io.cjs",f"http://127.0.0.1:{server.server_port}/",str(path)],
                               env=env,check=True,timeout=360)
            assert not desk.drafts.pending and desk.proofs.pending is None
            # Independently verify the bytes on disk after the browser checks
            # that the manifest and retained proof report the same digest.
            deliveries=list((desk.store/"exports").glob("*/高精度.tif"))
            assert len(deliveries)==1
            final=deliveries[0]
            report=json.loads((final.parent/"export.json").read_bytes())
            digest=hashlib.sha256()
            with final.open("rb") as stream:
                for block in iter(lambda:stream.read(1024*1024),b""):
                    digest.update(block)
            assert digest.hexdigest()==report["sha256"][final.name]
            print("TIFF on disk matches proof SHA-256")
        finally:
            server.shutdown()
            worker.join()


if __name__=="__main__":
    run()
