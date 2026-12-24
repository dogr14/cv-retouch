"""Read-only local jaw preview with optional saved ROI. Never commits or saves masks."""
import argparse
import base64
import json
from io import BytesIO
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image

import color_agent
import face_guard
import jaw_auto
import jaw_edit
import jaw_optimize
import style_m14 as m14
from local_agent import call
from project_paths import PROCESSED
from retouch_core import check
import workspaces


def encode(array):
    buf=BytesIO()
    Image.fromarray(array).save(buf,format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def curve_inputs(curve):
    check(isinstance(curve,dict) and curve.get("schema")=="jaw-curve/1"
          and isinstance(curve.get("binding"),dict),"无效的下颌曲线")
    inputs=curve["binding"]
    check(all(isinstance(inputs.get(k),str) for k in ("id","project","side","parser"))
          and type(inputs.get("revision")) is int and "width" in curve,
          "曲线缺少来源信息")
    return {key:inputs[key] for key in ("id","revision","side","parser","selection","weight_map")
            if inputs.get(key) is not None}


def request(desk,data):
    check(data.keys()<={"id","revision","side","width","selection","parser","draft","curve","weight_map","optimize"},
          "unknown jaw option")
    draft=data.get("draft",False)
    optimize=data.get("optimize",False)
    check(type(draft) is bool and type(optimize) is bool and not (draft and optimize),"invalid curve request")
    if "curve" in data:
        curve=data["curve"]
        inputs=curve_inputs(curve)
        check(curve["binding"]["project"]==desk.project["id"],"下颌曲线与当前工程不匹配")
        check(all(k not in data or data[k]==v for k,v in inputs.items()),"曲线与预览参数不匹配")
        data={**inputs,"width":curve["width"],**data}
    parser=data.get("parser","frozen")
    check(parser in ("frozen","zoom6","face19"),"unknown jaw parser")
    key,side=data["id"],data["side"]
    width=data.get("width",-2)
    step=jaw_auto.step_for(side,width)
    with desk.lock:
        flow=desk.pipeline(key)
        view=flow.view(flow.current(data["revision"]))
        check(not any("face_slim" in row["adjust"] for row in flow.enabled(view)),
              "已有自然瘦脸层，请先停用")
        stamp=desk.layer_stamp(key)
        job=flow.job(view)
        blocked=desk.exclusion(job)
        manual=desk.selection(key,data["selection"])[1] if "selection" in data else None
        paint=desk.selection(key,data["weight_map"])[1] if "weight_map" in data else None
        if paint is not None:
            blocked=(paint==0) if blocked is None else blocked|(paint==0)
        source,path,_=desk.paths[key]
        rec,(labels,_)=m14.frozen(path,m14.metadata(source)[0],m14.VERSION)
        binding=dict(id=key,project=desk.project["id"],revision=view["revision"],recipe=view["recipe"],
                     selection=data.get("selection"),protection=view["mask"],side=side,width=width,parser=parser)
        if paint is not None:
            binding["weight_map"]=data["weight_map"]
        if rec["mode"]!="detail":
            return dict(binding,state="unchanged",reason="需要精细分割及可靠的正脸定位")
        ctx=face_guard.for_step(path,rec,source,step)
        frame=color_agent.compose(desk,flow,view)
        influence=prior=None
        if draft or optimize or "curve" in data or paint is not None:
            base=jaw_edit.draft(frame,ctx,binding)
            edit=data.get("curve",base)
            if not draft or "curve" in data:
                adjusted,influence=jaw_edit.apply(ctx,base,edit,paint)
            if draft:
                l,t,r,b=base["crop"]
                check(stamp==desk.layer_stamp(key),"source changed")
                flow.current(data["revision"])
                return dict(binding,state="draft",curve=edit,crop=base["crop"],
                            files=dict(before=encode(frame[t:b,l:r])))
            binding["curve"]=edit
        detail=None
        if parser!="frozen":
            import jaw_detail
            detail=jaw_detail.prepare(frame,labels,ctx,parser)
            binding["inference"]=detail[2]
    # Work on the private snapshot. Other desk actions need not wait for the search.
    failure=None
    try:
        if optimize:
            decision,winner,prior=jaw_optimize.search(frame,labels,ctx,base,edit,paint=paint,
                                                      manual=manual,blocked=blocked,detail=detail)
            binding["optimization"]=decision
            if winner is None:
                failure="未找到可靠曲线 · "+decision["trials"][0]["reason"]
            else:
                binding["curve"],influence,result,grid,report=winner
        else:
            result,grid,report=jaw_auto.preview(frame,labels,adjusted if influence is not None else ctx,
                                                side,width,manual=manual,blocked=blocked,detail=detail,
                                                influence=influence)
    except ValueError as exc:
        failure=str(exc)
    with desk.lock:
        check(key in desk.paths and stamp==desk.layer_stamp(key),"source changed")
        flow.current(data["revision"])
        if failure is not None:
            return dict(binding,state="unchanged",reason=failure)
        l,t,r,b=report["geometry"]["box"]
        y,x=np.where(np.any(frame[t:b,l:r]!=result[t:b,l:r],axis=2))
        x0,x1=max(0,l+int(x.min())-100),min(frame.shape[1],l+int(x.max())+101)
        y0,y1=max(0,t+int(y.min())-100),min(frame.shape[0],t+int(y.max())+101)
        if influence is not None:
            x0,y0,x1,y1=base["crop"]
            check(l+x.min()>=x0 and t+y.min()>=y0 and l+x.max()<x1 and t+y.max()<y1,
                  "变形超出曲线审阅范围")
            report["source"]="optimized" if optimize and decision["improved"] else "edited"
        crop=np.s_[y0:y1,x0:x1]
        files=dict(before=encode(frame[crop]),after=encode(result[crop]),selection=encode(grid))
        if influence is not None:
            files["motion"]=encode(influence.image(base["crop"]))
        if prior is not None:
            files["prior"]=encode(prior)
        if detail is not None:
            files["guard"]=encode(detail[1].astype(np.uint8)*255)
        return dict(binding,state="review",report=report,crop=[x0,y0,x1,y1],files=files)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--id")
    p.add_argument("--revision",type=int)
    p.add_argument("--side",choices=tuple(jaw_auto.SIDES),help="subject's side")
    p.add_argument("--width",type=float)
    p.add_argument("--selection",help="saved selection ID limiting the search")
    p.add_argument("--weight-map",help="saved soft selection ID for displacement strength")
    edit=p.add_mutually_exclusive_group()
    edit.add_argument("--draft-curve",action="store_true",help="export a bound five-point draft")
    edit.add_argument("--curve",type=Path,help="replay a curve.json with its saved settings")
    p.add_argument("--optimize",action="store_true",help="compare local offsets against the starting curve")
    p.add_argument("--parser",choices=("frozen","zoom6","face19"),
                   help="frozen maps, aligned local segmentation, or optional non-commercial research model")
    p.add_argument("--out",type=Path,default=PROCESSED/"agent-jaw")
    args=p.parse_args()
    data={k:v for k,v in vars(args).items() if v is not None and
          k in ("id","revision","side","width","parser","selection","weight_map")}
    if args.draft_curve:
        if args.optimize:
            p.error("--optimize requires a preview, not --draft-curve")
        data["draft"]=True
    if args.optimize:
        data["optimize"]=True
    if args.curve is not None:
        check(args.curve.stat().st_size<=8192,"curve too large")
        curve=json.loads(args.curve.read_text(encoding="utf-8-sig"))
        inputs=curve_inputs(curve)
        data.setdefault("id",inputs["id"])
        if args.width is not None:
            curve["width"]=args.width
        data["curve"]=curve
        if args.project is None:
            args.project=curve["binding"]["project"]
    elif not {"id","revision","side"}<=data.keys():
        p.error("--id, --revision and --side are required unless replaying --curve")
    result=call(args.port,"agent-jaw",data,project=args.project or workspaces.DEFAULT)
    args.out.mkdir(exist_ok=True,parents=True)
    folder=Path(tempfile.mkdtemp(dir=args.out))
    files=result.pop("files",{})
    for name in ("before","after","selection","guard","motion","prior"):
        if name in files:
            (folder/(name+".png")).write_bytes(base64.b64decode(files[name],validate=True))
    if "curve" in result:
        (folder/"curve.json").write_text(json.dumps(result["curve"],indent=2),encoding="utf8")
    (folder/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    summary=dict(folder=str(folder.resolve()),state=result["state"],reason=result.get("reason"))
    if "optimization" in result:
        choice=result["optimization"]
        summary.update(trials=len(choice["trials"]),improved=choice["improved"],selected=choice["selected"])
    print(json.dumps(summary,ensure_ascii=False))


if __name__=="__main__":
    main()
