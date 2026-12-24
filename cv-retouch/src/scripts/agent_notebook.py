"""A project-scoped, read-only notebook runtime for typed CV cells."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import time

import agent_review
import color_ops
import color_metrics
import portrait_pipeline
import portrait_proportions as proportions
from retouch_core import check
import workspaces
from project_paths import CONFIG, PROCESSED

RUNTIME="changzhao.cv/1"
DEFAULT_PLAN=CONFIG/"agent_review_m28.json"
PORTRAIT_PLAN=DEFAULT_PLAN.with_name("agent_portrait_m30.json")
BEAUTY_TEMPLATES={
    "01_jaw":"轻收下颌","02_soft_v":"柔和 V 脸","03_eyes":"双眼微放大","04_chin":"缩短下巴",
    "05_neck_length":"拉长颈部","06_neck_width":"收窄颈部","07_shoulders":"收窄肩线",
    "08_waist":"轻收腰线","09_upper_arms":"收窄上臂",
    "10_contour_shoulders":"透明轮廓 · 收肩","11_contour_waist":"透明轮廓 · 收腰",
    "12_contour_arms":"透明轮廓 · 瘦上臂","13_contour_neck":"透明轮廓 · 长颈",
    "14_eye_spacing":"微收眼距","15_eye_corners":"轻提外眼角","16_nose":"收窄鼻翼",
    "17_lips":"微丰双唇","18_mouth":"微收嘴角间距"
}


def programs(plan):
    check(isinstance(plan,dict) and "scope" in plan,"expected a CV plan with scope and steps")
    analysis=dict(action="analyze")
    if "proportions" in plan:
        plan=plan.copy()
        options=plan.pop("proportions")
        proportions.validate(options)
        check(plan.get("scope")==proportions.SCOPE and plan.get("protect")==proportions.PROTECT,
              "invalid proportion scope")
        analysis=dict(action="proportions",options=options)
        if plan.keys()=={"scope","protect"}:
            yield "baseline",dict(action="inspect",**plan)
            yield "analysis",analysis
            return
        check("pipeline" in plan,"expected portrait plan")
    mixed="pipeline" in plan
    if mixed:
        portrait_pipeline.validate(plan)
    else:
        check(plan.keys()<={"scope","protect","steps","limits","target"},"invalid color plan")
        color_ops.validate(dict(color=color_ops.VERSION,steps=plan.get("steps")))
    limits=plan.get("limits",{})
    check(isinstance(limits,dict) and limits.keys()<=set(color_metrics.LIMITS)
          and all(type(v) is int and v>=0 for v in limits.values()),"invalid limits")
    yield "baseline",dict(action="inspect",scope=plan["scope"],protect=plan.get("protect",[]))
    yield "analysis",analysis
    for index,step in enumerate(plan["steps"],1):
        yield "step-"+str(index),dict(action="portrait" if mixed else "simulate",step=step,limits=limits)
    if mixed:
        yield "review",dict(action="proof")
    elif "target" in plan:
        yield "review",dict(action="compare",target=agent_review.validate_target(plan["target"]))


def build(binding,plan):
    cells=[]
    for key,program in programs(plan):
        fields=[json.dumps(k)+": "+json.dumps(v,ensure_ascii=False) for k,v in program.items()]
        cells.append(dict(cell_type="code",id=key,metadata={},execution_count=None,outputs=[],
                          source="{\n  "+",\n  ".join(fields)+"\n}"))
    return document(binding,cells)


def document(binding,cells):
    return dict(nbformat=4,nbformat_minor=5,metadata=dict(changzhao=binding,language_info=dict(name="json")),cells=cells)


def sources(book):
    check(book["nbformat"]==4 and all(c["cell_type"]=="code" for c in book["cells"]),
          "expected a CV working notebook")
    return [dict(id=c["id"],source=c["source"]) for c in book["cells"]]


def compile_cell(cells,key):
    # Only parse the requested prefix. A later broken cell cannot block earlier previews.
    check(isinstance(cells,list) and 2<=len(cells)<=color_ops.MAX_STEPS+3,"invalid cell count")
    names=[c["id"] for c in cells]
    end=len(names)-(names[-1]=="review")
    check((end>=3 or names==["baseline","analysis"]) and names[:end]==["baseline","analysis"]+["step-"+str(i) for i in range(1,end-1)]
          and key in names,"invalid cell order or ID")
    plan={}
    for cell in cells:
        name=cell["id"]
        if name=="analysis" and key!="analysis":
            continue
        raw=cell["source"]
        code=json.loads("".join(raw) if isinstance(raw,list) else raw)
        check(isinstance(code,dict),"expected a JSON operation")
        action=code.pop("action",None)
        if name=="baseline":
            check(action=="inspect" and set(code)=={"scope","protect"},"invalid baseline")
            plan.update(code)
        elif name=="analysis":
            if action=="proportions":
                check(code.keys()=={"options"} and plan["scope"]==proportions.SCOPE
                      and plan["protect"]==proportions.PROTECT,"invalid proportion analysis")
                proportions.validate(code["options"])
                plan["proportions"]=code["options"]
            else:
                check(len(cells)>2 and action=="analyze" and not code,"invalid analysis")
        elif name=="review":
            if "pipeline" in plan:
                check(action=="proof" and not code,"invalid portrait review")
            else:
                check(action=="compare" and set(code)=={"target"},"invalid review")
                plan["target"]=agent_review.validate_target(code["target"])
        else:
            if name=="step-1" and action=="portrait":
                check(names[-1]=="review","missing portrait proof")
                plan["pipeline"]=portrait_pipeline.VERSION
            expected="portrait" if "pipeline" in plan else "simulate"
            check(action==expected and set(code)=={"step","limits"},"invalid step")
            check(plan.setdefault("limits",code["limits"])==code["limits"],"inconsistent limits")
            plan.setdefault("steps",[]).append(code["step"])
        if name==key:
            return action,plan


def dispatch(desk,data,*,context=None):
    key=data["id"]
    revision=data["revision"]
    flow=desk.pipeline(key)
    state=flow.current(revision)
    binding=dict(runtime=RUNTIME,id=key,project=desk.project["id"],recipe=flow.scope[1],revision=revision)
    if data["action"]=="build":
        if data.get("template")=="proportions":
            check("plan" not in data,"cannot combine a plan and proportions")
            options=data.get("options",{})
            report=proportions.inspect(desk,flow,flow.view(state),options)
            plan=report["plan"] or dict(scope=proportions.SCOPE,protect=proportions.PROTECT)
            return build(binding,dict(plan,proportions=options))
        if "template" in data:
            name=data["template"]
            check(isinstance(name,str) and name in BEAUTY_TEMPLATES and "plan" not in data,"unknown template")
            plan=json.loads((DEFAULT_PLAN.parent/"beauty"/(name+".json")).read_text(encoding="utf-8-sig"))
        else:
            plan=data["plan"] if "plan" in data else json.loads(DEFAULT_PLAN.read_text(encoding="utf-8"))
        return build(binding,plan)
    check(data["action"]=="run" and data["binding"]==binding,"notebook belongs to another photo or revision")
    action,plan=compile_cell(data["cells"],data["cell"])
    start=time.perf_counter()
    if action=="proportions":
        report=proportions.inspect(desk,flow,flow.view(state),plan["proportions"])
        result=dict(report=report,files={},**binding)
    elif action in ("portrait","proof"):
        result=portrait_pipeline.run(desk,flow,flow.view(state),plan,action=="proof",
                                     {} if context is None else context)
    else:
        result=desk.colors.dispatch(dict(id=key,revision=revision,action=action,plan=plan))
    files=result.pop("files")
    summary=dict(action=action,elapsed=round(time.perf_counter()-start,3),**result)
    outputs=[dict(output_type="display_data",metadata={},data={"text/plain":json.dumps(summary,indent=2,ensure_ascii=False)})]
    # Pair the full views first, followed by the two native crops.
    def order(name):
        return (name[:2] if name.startswith("c") else "", "crop" in name, "after" in name)
    for filename in sorted(files,key=order):
        encoded=files[filename]
        mime="image/png" if filename.endswith(".png") else "image/jpeg"
        outputs.append(dict(output_type="display_data",metadata={},data={"text/plain":filename,mime:encoded}))
    return dict(outputs=outputs)


def execute(book,run,cell=None):
    binding=book["metadata"]["changzhao"]
    check(binding["runtime"]==RUNTIME,"unsupported notebook runtime")
    result=document(binding,[])
    cells=sources(book)
    check(cell is None or cell in [c["id"] for c in cells],"unknown cell")
    count=0
    for c in cells:
        row=dict(c,cell_type="code",metadata={},outputs=[],execution_count=None)
        result["cells"].append(row)
        if cell is None or c["id"]==cell:
            count+=1
            response=run(dict(action="run",binding=binding,cells=cells,cell=c["id"]))
            row.update(execution_count=count,outputs=response["outputs"])
    return result


def main():
    from local_agent import call
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--describe",action="store_true",help="list supported portrait operations")
    parser.add_argument("--id")
    parser.add_argument("--name",help="optional readable name for a new run")
    parser.add_argument("--project",default=workspaces.DEFAULT)
    parser.add_argument("--revision",type=int)
    parser.add_argument("--port",type=int,default=8765)
    inputs=parser.add_mutually_exclusive_group()
    inputs.add_argument("--book",type=Path)
    inputs.add_argument("--plan",type=Path)
    inputs.add_argument("--proportions",action="store_true",help="build a photo-specific proportion notebook")
    parser.add_argument("--hairline",type=float,nargs=2,metavar=("X","Y"),help="normalized central hairline point")
    ranges=parser.add_mutually_exclusive_group()
    ranges.add_argument("--cell",help="force one cell")
    ranges.add_argument("--from-cell",help="reuse previous steps and recalculate from here")
    ranges.add_argument("--through",help="run through this cell, using the cache")
    parser.add_argument("--detach",action="store_true",help="print the queued job and exit")
    parser.add_argument("--export-png",action="store_true",help="save the final native portrait proof in project exports")
    monitor=parser.add_mutually_exclusive_group()
    monitor.add_argument("--status",metavar="RUN")
    monitor.add_argument("--cancel",metavar="RUN")
    monitor.add_argument("--download",metavar="RUN")
    parser.add_argument("--out",type=Path,default=PROCESSED/"agent-notebook")
    args=parser.parse_args()
    if args.describe:
        print(json.dumps(portrait_pipeline.describe(),ensure_ascii=False,indent=2))
        return
    if not args.id:
        parser.error("pass --id from the photo catalog")

    def send(path,data=None):
        return call(args.port,"runs"+path,data,project=args.project)
    run=args.status or args.cancel or args.download
    if args.hairline and not args.proportions:
        parser.error("--hairline requires --proportions")
    if run and args.proportions:
        parser.error("--proportions submits a new notebook")
    if run and args.export_png:
        parser.error("--export-png applies only when submitting a new portrait run")
    if not re.fullmatch("[a-f0-9]{24}",args.id) or run and not re.fullmatch("[a-f0-9]{32}",run):
        parser.error("invalid photo or run ID")
    if not run:
        if args.revision is None:
            parser.error("pass --revision from color open")
        payload=dict(action="submit",id=args.id,revision=args.revision)
        if args.export_png:
            payload["export_png"]=True
        if args.plan:
            payload["plan"]=json.loads(args.plan.read_text(encoding="utf-8-sig"))
        if args.proportions:
            options=dict(hairline=args.hairline) if args.hairline else {}
            book=call(args.port,"notebook",dict(action="build",template="proportions",id=args.id,
                       revision=args.revision,options=options),project=args.project)
            payload.update(cells=sources(book),binding=book["metadata"]["changzhao"])
        if args.book:
            book=json.loads(args.book.read_text(encoding="utf-8-sig"))
            payload.update(cells=sources(book),binding=book["metadata"]["changzhao"])
        for mode,cell in (("cell",args.cell),("from",args.from_cell),("through",args.through)):
            if cell:
                payload.update(mode=mode,cell=cell)
        payload["name"]=args.name or (args.plan.stem if args.plan else
                                      args.book.stem if args.book else
                                      "人像比例分析" if args.proportions else "调色实验")
        status=send("",payload)
        run=status["run"]
        if args.detach:
            print(json.dumps(status))
            return
    path="/"+args.id+"/"+run
    if args.status or args.cancel:
        status=send("",dict(action="cancel",id=args.id,run=run)) if args.cancel else send(path)
        print(json.dumps(status,ensure_ascii=False))
        return
    if not args.download:
        while status["state"] in ("queued","running","stopping"):
            time.sleep(.35)
            status=send(path)
        if status["state"]!="completed":
            parser.error(run+" "+status.get("error",status["state"]))
    result=send(path+"/notebook")
    args.out.mkdir(exist_ok=True,parents=True)
    dest=Path(tempfile.mkdtemp(dir=args.out))/"work.ipynb"
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    if args.export_png or args.proportions:
        info=dict(run=run,book=str(dest.resolve()))
        if args.export_png:
            info["png"]=f"http://127.0.0.1:{args.port}"+status["png"]
        if args.proportions:
            analysis=result["cells"][1]["outputs"]
            if analysis:
                report=json.loads(analysis[0]["data"]["text/plain"])["report"]
                path=dest.with_name("proportions.json")
                path.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
                info.update(report=str(path.resolve()),trials=report["trials"],notes=report["notes"])
            if len(result["cells"])>2:
                _,plan=compile_cell(sources(result),"review")
                path=dest.with_name("plan.json")
                path.write_text(json.dumps(plan,indent=2,ensure_ascii=False),encoding="utf-8")
                info["plan"]=str(path.resolve())
        print(json.dumps(info,ensure_ascii=False))
    else:
        print(dest.resolve())


if __name__=="__main__":
    main()
