"""Opt-in check on the retained M3.6 photo and a disposable working desk."""
import argparse
import base64
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import threading

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import benchmark_shadow as ref
import color_agent
import review_web as web
from local_agent import call
from project_paths import CHECKS, INPUTS, PROCESSED
from retouch_core import check


def run(out, parser):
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
            call(server.server_port,"color",dict(id=key,action="open"))
            flow=desk.pipeline(key)
            view=flow.view(flow.read())
            before=color_agent.compose(desk,flow,view)
            with Image.open(CHECKS/"m36-curve-01"/name/"selected"/"selection.png") as img:
                manual=np.asarray(img)
            record=desk.save_selection(dict(flow.job(view),name="jaw",weights=base64.b64encode(manual).decode()))
            result={}
            for mode,kwargs in (("automatic",{}),("assisted",record)):
                data=dict(id=key,revision=view["revision"],parser=parser,side="right",**kwargs)
                report=call(server.server_port,"agent-jaw",data)
                if report["state"]=="review":
                    files=report.pop("files")
                    l,t,r,b=report["crop"]
                    def read(k):
                        with Image.open(BytesIO(base64.b64decode(files[k]))) as img:
                            return np.array(img)
                    check(np.array_equal(before[t:b,l:r],read("before")),"base mismatch")
                    if kwargs:
                        check((read("selection")<=manual).all(),"manual scope escaped")
                    after=before.copy()
                    after[t:b,l:r]=read("after")
                    sub=out/mode
                    sub.mkdir()
                    report["reference"]=ref.inspect(sub,name,sha,before,after)
                    report["coverage"]=ref.coverage(report["reference"]["texture_px"])
                    del after
                result[mode]=report
                print(mode,report.get("coverage",report.get("reason")),flush=True)
            check(view==flow.view(flow.read()) and len(desk.selections(key))==1,"unexpected mutation")
            ref.bench.save(out/"result.json",result)
        finally:
            server.shutdown()
            worker.join()
            desk.timeline.close()


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",required=True,type=Path)
    ap.add_argument("--parser",choices=["frozen","zoom6","face19"],default="zoom6")
    args=ap.parse_args()
    run(args.out,args.parser)
