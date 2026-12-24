"""Offline verification of a frozen face step. No inference, server or project database."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

import face_guard
import face_slim
from retouch import load
from retouch_core import check, cv2, np


def digest(value):
    if isinstance(value,dict):
        value=json.dumps(value,sort_keys=True,allow_nan=False,separators=(",",":")).encode()
    return hashlib.sha256(value).hexdigest()


def runtime(version=face_slim.VERSION):
    registry={r["version"]:r for r in (face_slim.REGISTRY,face_slim.MESH_REGISTRY,
                                       face_slim.CURVE_REGISTRY,face_slim.SHADOW_REGISTRY,
                                       face_slim.EXTENDED_REGISTRY)}.get(version)
    check(registry is not None,"不支持的瘦脸版本")
    return dict(version=registry["version"],registry=digest(registry),opencv=cv2.__version__,
                numpy=np.__version__,models=face_guard.MODELS)


def freeze(folder,before,after,grid,ctx,step,geometry,*,save_input=False):
    folder.mkdir()
    record=dict(runtime=runtime(step["version"]),context=ctx,step=step,geometry=geometry,
                input_sha256=digest(before),output_sha256=digest(after),grid_sha256=digest(grid))
    Image.fromarray(grid).save(folder/"scope.png")
    if save_input:
        Image.fromarray(before).save(folder/"input.png",compress_level=2)
    record["digest"]=digest(record)
    with (folder/"face-slim.json").open("x",encoding="utf-8") as stream:
        json.dump(record,stream,ensure_ascii=False,indent=2,allow_nan=False)


def replay(folder,frame):
    rec=face_guard.read(folder/"face-slim.json")
    check(rec.pop("digest",None)==digest(rec),"瘦脸记录校验失败")
    check(rec["runtime"]==runtime(rec["step"]["version"]),"瘦脸版本、依赖、模型或参数表已变化")
    check(digest(frame)==rec["input_sha256"],"输入像素与冻结记录不匹配")
    with Image.open(folder/"scope.png") as im:
        check(im.mode=="L" and im.size==(1024,1024),"选区格式错误")
        grid=np.array(im)
    check(digest(grid)==rec["grid_sha256"],"选区哈希不符")
    after=frame.copy()
    stats=face_slim.render(after,grid,rec["context"],rec["step"])
    check(stats==rec["geometry"] and digest(after)==rec["output_sha256"],"重放像素或几何检查不一致")
    return after


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    parser.add_argument("--input",type=Path,help="required for a benchmark without an embedded input")
    parser.add_argument("--out",type=Path,help="optional new verification PNG")
    args=parser.parse_args()
    result=replay(args.bundle,load(args.input or args.bundle/"input.png",False))
    if args.out:
        with args.out.open("xb") as stream:
            Image.fromarray(result).save(stream,format="PNG")
    print(json.dumps(dict(pixel_sha256=digest(result),verified=True,review="待确认"),ensure_ascii=False))
