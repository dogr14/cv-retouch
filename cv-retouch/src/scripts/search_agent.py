"""Loopback M1.7 client. Search without voting or recording corrections."""
import argparse
import json
from pathlib import Path
from local_agent import call
from functools import partial


def run(args):
    send=partial(call,args.port,project=getattr(args,"project","default"))
    revision=getattr(args,"commit_revision",None)
    if revision is not None and not args.id:
        raise ValueError("specify --id")
    if not args.id:
        if args.export or args.profile or args.mask:
            raise ValueError("specify --id")
        state=send("state")
        return dict(photos=[{k:i[k] for k in ("name","id")} for i in state["items"]],
                    search=state["registry"]["search"])
    job=dict(id=args.id,style=args.style,mask=args.mask,radius=args.radius)
    if revision is not None:
        current=send("pipeline/"+args.id)
        if current.get("revision")!=revision:
            raise ValueError("处理版本不匹配，请先读取工程记录")
        if args.mask and args.mask!=current["mask"]:
            raise ValueError("请使用当前保护层")
        if args.export:
            raise ValueError("请先查看已提交的版本，再从工作台导出")
        job.update(mask=current["mask"],params=current["params"])
    if args.profile:
        p=json.loads(args.profile.read_text(encoding="utf-8-sig"))
        if not isinstance(p,dict) or p.get("engine")!="m1.4" or not all(
                isinstance(p.get(k),dict) for k in ("base","parameters")):
            raise ValueError("expected m1.4 profile")
        job["params"]={**p["base"],**p["parameters"]}
    result=send("search",job)
    if revision is not None:
        result["pipeline"]=send("pipeline",dict(id=args.id,action="profile",revision=revision,params=result["params"]))
    if args.export:
        result["export"]=send("export",dict(id=args.id,params=result["params"],mask=args.mask))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--project",default="default")
    parser.add_argument("--id")
    parser.add_argument("--style",default="common")
    parser.add_argument("--mask",default="",help="saved protection revision")
    parser.add_argument("--profile",type=Path,help="start with a saved portrait profile")
    parser.add_argument("--radius",type=int,default=20)
    parser.add_argument("--commit-revision",type=int,help="commit search to this exact project revision")
    parser.add_argument("--export",action="store_true")
    try:
        print(json.dumps(run(parser.parse_args()),ensure_ascii=False,indent=2))
    except (OSError,ValueError) as exc:
        parser.error(str(exc))
