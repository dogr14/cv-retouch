"""Run M5.2 and M5.3 tests with the existing refined DSC_2692 and a temporary workspace."""
import argparse
import base64
from io import BytesIO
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
import benchmark_shadow as ref
import color_agent
from local_agent import call
from project_paths import CHECKS, INPUTS, PROCESSED
from retouch_core import check
import review_web as web


def run(out):
    name="DSC_2692"
    sha=ref.FIXED[name][0]
    key=sha[:24]
    source=INPUTS/(name+".png")
    check(web.metadata(source)[0]["sha256"]==sha,"input mismatch")
    path=PROCESSED/"review-local/refined/m1.7.1"/key/"detail/recipe.json"
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp,web.bind_server(0,False) as server:
        desk=web.Desk(Path(tmp).resolve())
        desk.add(source,path.parent.parent/"base",path,source.name)
        desk.items[key]["fine"]=True
        server.desk=desk
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            port=server.server_port
            call(port,"color",dict(id=key,action="open"))
            flow=desk.pipeline(key)
            view=flow.view(flow.read())
            env=dict(os.environ,NODE_PATH=os.environ.get("NODE_PATH",str(CHECKS/"m24-browser/node_modules")))
            subprocess.run(["node","tests/check_jaw_editor.cjs",f"http://127.0.0.1:{port}/",str(out)],
                           env=env,check=True,timeout=160)
            before=color_agent.compose(desk,flow,view)
            data=dict(id=key,revision=view["revision"],parser="zoom6",side="right")
            curve=json.loads((out/"curve.json").read_text(encoding="utf8"))
            paint=json.loads((out/"paint.json").read_text(encoding="utf8"))
            rev=paint["binding"]["weight_map"]
            _,mask=desk.selection(key,rev)
            check(len(np.unique(mask))>2 and mask.min()==0 and mask.max()==204,"desk brush lost opacity")
            cli=json.loads(subprocess.check_output(
                [sys.executable,"-B","-X","utf8","src/scripts/agent_jaw.py","--port",str(port),
                 "--curve",str(out/"curve.json"),"--out",str(out/"cli")],encoding="utf8",timeout=120))
            check(cli["state"]=="review" and
                  (Path(cli["folder"])/"after.png").read_bytes()==(out/"web-after.png").read_bytes(),
                  "CLI replay differs from the browser")
            optimized=json.loads((out/"optimized.json").read_text(encoding="utf8"))
            weighted=json.loads((out/"paint-optimized.json").read_text(encoding="utf8"))
            search=json.loads(subprocess.check_output(
                [sys.executable,"-B","-X","utf8","src/scripts/agent_jaw.py","--port",str(port),
                 "--curve",str(out/"curve.json"),"--optimize","--out",str(out/"cli")],encoding="utf8",timeout=120))
            directory=Path(search["folder"])
            check(search["improved"] and (directory/"after.png").read_bytes()==(out/"optimized-after.png").read_bytes()
                  and (directory/"prior.png").read_bytes()==(out/"web-after.png").read_bytes(),
                  "CLI optimization differs from the browser")
            search_info=json.loads((directory/"report.json").read_text(encoding="utf8"))["optimization"]
            results={}
            for mode,kwargs in (("auto",{}),("neutral",dict(curve=dict(curve,weights=[1]*5))),
                                ("web",dict(curve=curve)),("offset",dict(curve=dict(curve,offset_px=[0,0,-2,0,0]))),
                                ("paint",dict(curve=paint)),("optimized",dict(curve=optimized)),
                                ("paint-optimized",dict(curve=weighted))):
                report=call(port,"agent-jaw",dict(data,**kwargs))
                check(report["state"]=="review",str(report.get("reason")))
                files=report.pop("files")
                l,t,r,b=report["crop"]
                def read(k):
                    with Image.open(BytesIO(base64.b64decode(files[k]))) as img:
                        return np.array(img)
                check(np.array_equal(before[t:b,l:r],read("before")),"base mismatch")
                if mode in ("paint","optimized","paint-optimized"):
                    check(base64.b64decode(files["after"])==(out/(mode+"-after.png")).read_bytes(),
                          mode+" browser preview differs from replay")
                if mode=="optimized":
                    report["optimization"]=search_info
                after=before.copy()
                after[t:b,l:r]=read("after")
                check(np.count_nonzero(np.any(after!=before,axis=2))==report["report"]["changed"],"crop lost changes")
                sub=out/mode
                sub.mkdir()
                report["reference"]=ref.inspect(sub,name,sha,before,after)
                report["coverage"]=ref.coverage(report["reference"]["texture_px"])
                report["pixels"]=ref.bench.digest(after)
                results[mode]=report
                print(mode,report["coverage"],report["report"]["geometry"]["max_motion_px"],flush=True)
                del after
            check(results["auto"]["pixels"]==results["neutral"]["pixels"],"neutral curve drift")
            check(results["web"]["pixels"]!=results["neutral"]["pixels"],"weight ignored")
            check(results["offset"]["pixels"]!=results["web"]["pixels"],"offset ignored")
            check(results["optimized"]["coverage"]["inward"]>results["web"]["coverage"]["inward"],
                  "optimization did not improve the independent reference")
            check(results["paint"]["report"]["geometry"]["max_motion_px"] <
                  results["neutral"]["report"]["geometry"]["max_motion_px"],"paint ignored")
            check(view==flow.view(flow.read()) and [row["selection"] for row in desk.selections(key)]==[rev],
                  "unexpected mutation")
            ref.bench.save(out/"result.json",results)
        finally:
            server.shutdown()
            worker.join()
            desk.timeline.close()


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",required=True,type=Path)
    run(ap.parse_args().out)
