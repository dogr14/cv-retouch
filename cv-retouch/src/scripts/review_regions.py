"""Run the three-photo M1.7.2 region study in an isolated desk."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from PIL import Image
from retouch_core import cv2, np, check
from review_web import Desk, ROOT, bind_server, write_json
from local_agent import call
from project_paths import INPUTS, PROCESSED, SCRIPTS


COLORS={"arms":(252,185,78),"legs":(112,175,255),"left_hand":(129,60,255),
        "right_hand":(45,239,198),"lips":(10,255,160),"eyes":(20,235,249),"brows":(255,201,5)}


def sample(desk,key,port):
    report={}
    for part,color in COLORS.items():
        try:
            response=call(port,"regions",dict(id=key,part=part))
        except ValueError as error:
            if part!="legs" or "肢体定位不可靠" not in str(error):
                raise
            report[part]=dict(skipped=str(error))
            continue
        weights=np.frombuffer(base64.b64decode(response["weights"]),np.uint8).reshape(1024,1024)
        report[part]=response["info"]
        frame=desk.region_frame[1]
        if part=="arms":
            img=frame.rgb.copy()
        a=cv2.resize(weights,img.shape[1::-1])[:,:,None]/440.
        img[:]=(a*np.array(color)+(1-a)*img).astype(np.uint8)
    f=np.asarray(frame.landmarks)*frame.scale
    x,y=np.round(f[30]).astype(int)
    r=int(.76*np.linalg.norm(f[16]-f[0]))
    crop=img[max(0,y-r):y+r,max(0,x-r):x+r]
    return np.hstack([cv2.resize(img,(300,450)),cv2.resize(crop,(450,450))]),report


def roundtrip(desk,key,port):
    def client(*args):
        command=[sys.executable,"-X","utf8","-B",str(SCRIPTS/"local_agent.py"),"--port",str(port),"--id",key,*args]
        return json.loads(subprocess.check_output(command))
    check(not desk.selections(key),"draft saved unexpectedly")
    rev=client("--part","lips","--save-as","Lip test")["selection"]
    check(len(desk.selections(key))==1,"save failed")
    response=client("--selection",rev,"--saturation","8","--export")
    folder=desk.store/"exports"/response["run"]
    with (folder/"recipe.json").open(encoding="utf-8") as stream:
        local=json.load(stream)["local"]
    check(local["changed"]>0 and local["selection"]==rev,"invalid local adjustment")
    _,grid=desk.selection(key,rev)
    with Image.open(folder/"local.png") as mask:
        check(np.array_equal(grid,np.asarray(mask)),"export mask differs from selection")
    check((folder/"retouch.ipynb").is_file(),"missing notebook")
    return dict(changed=local["changed"],mask_equal=True,notebook=True)


def run(out):
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    stats={}
    with TemporaryDirectory() as tmp,bind_server(0,False) as server:
        desk=Desk(Path(tmp))
        server.desk=desk
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            for n in ("2692","2709","2718"):
                src=INPUTS/f"DSC_{n}.png"
                prev=PROCESSED/"m13-study-02"/n
                recipe=PROCESSED/"m14-study-02"/n/"recipe.json"
                key=desk.add(src,prev,recipe,src.name)
                row,stats[n]=sample(desk,key,server.server_port)
                rows.append(row)
                print(n,"computed",sum("pixels" in v for v in stats[n].values()),flush=True)
                if n=="2692":
                    first=key
            Image.fromarray(np.vstack(rows)).save(out/"parts.jpg",quality=96,subsampling=0)
            write_json(out/"report.json",stats)
            result=roundtrip(desk,first,server.server_port)
            print(result)
            write_json(out/"agent.json",result)
        finally:
            server.shutdown()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    run(parser.parse_args().out)
