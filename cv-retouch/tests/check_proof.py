"""Fast Edge proof exercise on a disposable P3 color chart. No real portraits."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import precision_io as precision
import review_web as web
from project_paths import CHECKS


def chart(root,desk):
    src=root/"chart.png"
    colors=np.array([[65535,0,0],[0,65535,0],[0,0,65535],[32000]*3,
                     [51000,33000,30000],[14000,40500,49500]],dtype=np.uint16)
    rgb=np.tile(np.repeat(colors,120,axis=0)[None,:,:],(480,1,1))
    rgb[240:]=np.rint(rgb[240:]*np.linspace(1,.01,240)[:,None,None]).astype(np.uint16)
    precision.png(src,rgb,precision.profile("Display P3"))
    source,info=web.metadata(src)
    grid=np.zeros((1024,1024),np.uint8)
    profile=dict(engine=web.m14.VERSION,parameters=web.m14.ZERO,base=web.BASE)
    maps=web.m14.save_maps(root,(grid,grid))
    recipe=dict(source=source,profile=profile,base=web.BASE,mode="locked",landmarks=[],maps=maps,layers={},crop=None)
    recipe["digest"]=web.m14.digest(recipe)
    web.write_json(root/"recipe.json",recipe)
    base=root/"base"
    base.mkdir()
    Image.fromarray(web.load(src)).save(base/"retouched.png")
    web.write_json(base/"recipe.json",dict(source=source,maps=maps,profile=dict(parameters=web.BASE)))
    key=desk.add(src,base,root/"recipe.json",src.name)
    desk.items[key].update(fine=True,media=info)
    return key


def run():
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp,web.bind_server(0,False) as server:
        root=Path(tmp)
        server.desk=desk=web.Desk(root/"work")
        key=chart(root,desk)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            env=dict(os.environ,NODE_PATH=os.environ.get("NODE_PATH",str(CHECKS/"m24-browser/node_modules")))
            subprocess.run(["node","tests/check_proof.cjs",f"http://127.0.0.1:{server.server_port}/"],
                            env=env,check=True,timeout=80)
            result=subprocess.run([sys.executable,"-B","-X","utf8","src/scripts/local_agent.py","pipeline",
                    "--port",str(server.server_port),"--id",key,"--revision","0",
                    "--proof-spec","config/export_p3_tiff.json","--proof-display","sRGB"],
                    capture_output=True,check=True,timeout=45)
            data=json.loads(result.stdout)
            assert "images" not in data and "run" not in data
            assert data["gamut"]["output_changed"]==0 and data["gamut"]["display_changed"]>0
            print("Agent: summary without image bytes or a published export OK")
            assert not desk.project_files(key)["exports"] and desk.proofs.pending is None
            def cli(*options):
                command=[sys.executable,"-B","-X","utf8","src/scripts/local_agent.py","pipeline",
                         "--port",str(server.server_port),"--id",key,"--revision","0",*options]
                return json.loads(subprocess.run(command,capture_output=True,check=True,timeout=45).stdout)
            spec="config/export_p3_tiff.json"
            saved=cli("--proof-spec",spec,"--keep-proof")
            assert "images" not in saved
            token=saved["proof_token"]
            changed=cli("--proof-spec",spec,"--proof-token",token,"--proof-display","Display P3")
            assert changed["reused_proof"] and changed["gamut"]["display_changed"]==0
            assert cli("--discard-proof",token)["discarded"]
            saved=cli("--proof-spec",spec,"--keep-proof")
            result=cli("--export-spec",spec,"--proof-token",saved["proof_token"])
            assert result["reused_proof"] and result["delivery_sha256"]==saved["delivery_sha256"]
            assert len(desk.project_files(key)["exports"])==1 and desk.proofs.pending is None
            print("Agent: hold, display refresh, discard and reuse OK")
            assert len(desk.pipeline(key).history())==1
        finally:
            server.shutdown()
            worker.join()
            desk.timeline.close()


if __name__=="__main__":
    run()
