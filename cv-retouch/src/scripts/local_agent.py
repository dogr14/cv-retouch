"""Small loopback client. Only returns metadata to the agent, never image bytes."""
import argparse
import base64
from http.client import HTTPConnection
import json
import os
import shutil
from pathlib import Path
import re
import tempfile
import sys
import uuid
import sqlite3
import task_bridge
from functools import partial
import workspaces
from project_paths import PROCESSED


def call(port,path,data=None,*,project=workspaces.DEFAULT):
    conn=HTTPConnection("127.0.0.1",port,timeout=300)
    try:
        conn.request("POST" if data else "GET",workspaces.prefix(project)+"/api/"+path,json.dumps(data) if data else None,
                     {"X-Desk":"1","Content-Type":"application/json"})
        response=conn.getresponse()
        result=json.loads(response.read())
        if response.status!=200:
            raise ValueError(result.get("error","request failed"))
        return result
    finally:
        conn.close()


def run(args):
    project=getattr(args,"project",workspaces.DEFAULT)
    send=partial(call,args.port,project=project)
    if args.part:
        if (not args.id or not re.fullmatch("[0-9a-f]{24}",args.id) or args.selection or args.layers
                or args.export or any(getattr(args,k) for k in CONTROLS)):
            raise ValueError("use --part with --id separately from local adjustments")
        payload=dict(id=args.id,part=args.part,mask=args.mask or "")
        parent=None
        if args.from_selection is not None:
            if args.mask is not None:
                raise ValueError("--from-selection already includes its protection layer")
            records=send("selections/"+args.id)
            parent=next((row for row in records if row["selection"]==args.from_selection),None)
            if parent is None:
                raise ValueError("base selection not found on this photo")
            payload["mask"]=parent["mask"]
        for key in ("point","negative","candidate"):
            if getattr(args,key) is not None:
                payload[key]=getattr(args,key)
        result=send("regions",payload)
        info=result["info"]
        if args.save_as is not None:
            if parent is None:
                items=send("state")["items"]
                item=next(it for it in items if it["id"]==args.id)
                params={**item["base"],**item["params"]}
            else:
                params=parent["params"]
            saved=send("selections",dict(id=args.id,weights=result["weights"],
                       mask=payload["mask"],name=args.save_as,params=params))
            info.update(saved)
        return info
    if any(v is not None for v in (args.point,args.negative,args.candidate,args.mask,args.save_as,args.from_selection)):
        raise ValueError("region options require --part")
    if not args.id:
        if args.selection or args.export or args.layers:
            raise ValueError("specify --id and --selection")
        return [{k:item[k] for k in ("id","name")} for item in send("state")["items"]]
    if not re.fullmatch("[0-9a-f]{24}",args.id):
        raise ValueError("invalid photo ID")
    if args.layers:
        if args.selection or any(getattr(args,k) for k in CONTROLS):
            raise ValueError("--layers cannot be combined with single-selection options")
        payload=dict(id=args.id,layers=json.loads(args.layers.read_text(encoding="utf-8-sig")))
    elif not args.selection:
        if args.export:
            raise ValueError("specify --selection")
        return send("selections/"+args.id)
    else:
        payload=dict(id=args.id,selection=args.selection,adjust={k:getattr(args,k) for k in CONTROLS})
    if args.export:
        return send("local/export",payload)
    result=send("local/preview",payload)
    root=workspaces.lookup(DATABASE,project)[1]/"agent-previews"
    root.mkdir(exist_ok=True,parents=True)
    dest=Path(tempfile.mkdtemp(dir=root))
    for name in ("before","after"):
        path=dest/(name+".jpg")
        path.write_bytes(base64.b64decode(result[name],validate=True))
        result[name]=str(path)
    return result


CONTROLS=("exposure","warmth","saturation","smooth","sculpt")
DATABASE=PROCESSED/"review-local"/"reviews.sqlite"


def task_command(argv,db=DATABASE):
    cli=argparse.ArgumentParser(description="Inspect explicit browser handoffs or submit a preview only.")
    cli.add_argument("command",choices=["active","adjust"])
    cli.add_argument("--port",type=int,help="use direct HTTP instead of the workspace queue")
    cli.add_argument("--project",default=workspaces.DEFAULT)
    cli.add_argument("--task",required=argv[0]=="adjust")
    cli.add_argument("--revision",type=int)
    cli.add_argument("--request-id")
    cli.add_argument("--text")
    cli.add_argument("--relative",action="store_true")
    for k in CONTROLS:
        cli.add_argument("--"+k,type=int)
    a=cli.parse_args(argv)
    if not a.port:
        db=workspaces.lookup(db,a.project)[1]/db.name
    if a.command=="active":
        rows=call(a.port,"local/tasks/active",project=a.project) if a.port else task_bridge.active(db)
        return [row for row in rows if not a.task or row["task"]==a.task]
    if not re.fullmatch("[0-9a-f]{32}",a.task) or a.revision is None:
        cli.error("pass --task and --revision from active")
    changes=[dict(control=k,op="add" if a.relative else "set",value=getattr(a,k))
             for k in CONTROLS if getattr(a,k) is not None]
    if bool(a.text)==bool(changes) or (a.text and a.relative):
        cli.error("use either --text or one or more numeric controls")
    data=dict(expected_revision=a.revision,request_id=a.request_id or uuid.uuid4().hex)
    if a.text:
        data["text"]=a.text
    else:
        data["plan"]=dict(status="preview",changes=changes)
    if a.port:
        return call(a.port,"local/tasks/"+a.task+"/preview",data,project=a.project)
    return task_bridge.submit(db,a.task,data)


def pipeline_command(argv):
    cli=argparse.ArgumentParser(description="Inspect a project recipe or commit a versioned global CV profile.")
    cli.add_argument("--port",type=int,default=8765)
    cli.add_argument("--project",default=workspaces.DEFAULT)
    cli.add_argument("--id",required=True)
    cli.add_argument("--revision",type=int)
    actions=cli.add_mutually_exclusive_group()
    actions.add_argument("--export-spec",type=Path)
    actions.add_argument("--proof-spec",type=Path,help="check a temporary delivery without publishing images")
    cli.add_argument("--proof-display",choices=("sRGB","Display P3"))
    cli.add_argument("--keep-proof",action="store_true",help="temporarily retain this verified delivery")
    cli.add_argument("--proof-token",help="reuse retained files for a new display preview or final export")
    actions.add_argument("--discard-proof",metavar="TOKEN",help="release a retained proof without exporting")
    actions.add_argument("--history",action="store_true")
    actions.add_argument("--face-slim",type=Path,help="add or replace the natural face layer")
    actions.add_argument("--undo",action="store_true")
    actions.add_argument("--redo",action="store_true")
    actions.add_argument("--profile",type=Path)
    actions.add_argument("--preset",help="project preset name")
    actions.add_argument("--save-as",help="store current global parameters as a preset")
    a=cli.parse_args(argv)
    if not re.fullmatch("[a-f0-9]{24}",a.id):
        cli.error("invalid photo ID")
    send=partial(call,a.port,project=a.project)
    if a.proof_display and not a.proof_spec:
        cli.error("--proof-display requires --proof-spec")
    if a.keep_proof and (not a.proof_spec or a.proof_token is not None):
        cli.error("--keep-proof requires a new --proof-spec")
    if a.proof_token is not None and not (a.export_spec or a.proof_spec):
        cli.error("--proof-token requires --proof-spec or --export-spec")
    for token in (a.discard_proof,a.proof_token):
        if token is not None and not re.fullmatch("[a-f0-9]{32}",token):
            cli.error("invalid proof token")
    if a.discard_proof:
        return send("pipeline",dict(id=a.id,action="discard_proof",proof_token=a.discard_proof))
    if a.export_spec or a.proof_spec:
        if a.revision is None:
            cli.error("pass --revision from pipeline")
        spec=json.loads((a.proof_spec or a.export_spec).read_text(encoding="utf-8-sig"))
        if not isinstance(spec,dict) or spec.get("format") not in send("registry")["io"]["formats"]:
            cli.error("unsupported export format")
        payload=dict(id=a.id,action="export",revision=a.revision,spec=spec)
        if a.proof_spec:
            payload.update(action="proof",display_profile=a.proof_display or "sRGB",images=False)
            if a.keep_proof:
                payload["retain"]=True
        if a.proof_token:
            payload["proof_token"]=a.proof_token
        return send("pipeline",payload)
    if a.history:
        return send("pipeline/"+a.id+"/history")
    current=send("pipeline/"+a.id)
    if not current:
        raise ValueError("请在工作台中先打开目标照片")
    if a.save_as:
        return send("presets",dict(id=a.id,name=a.save_as,params=current["params"]))
    if a.undo or a.redo or a.face_slim:
        if a.revision is None:
            cli.error("pass --revision from pipeline")
        action="undo" if a.undo else "redo" if a.redo else "face_slim"
        payload=dict(action=action,id=a.id,revision=a.revision)
        if a.face_slim:
            plan=json.loads(a.face_slim.read_text(encoding="utf-8-sig"))
            if not (isinstance(plan,dict) and set(plan)=={"pipeline","scope","steps"}
                    and plan["pipeline"]=="portrait/1" and isinstance(plan["scope"],dict)
                    and isinstance(plan["steps"],list) and len(plan["steps"])==1):
                cli.error("需要一条自然瘦脸步骤，额外保护和限制请用 Notebook 预览")
            payload["step"]=plan["steps"][0]
            if plan["scope"].keys()=={"selection"} and isinstance(plan["scope"]["selection"],str):
                payload["selection"]=plan["scope"]["selection"]
            elif plan["scope"]!={"region":"face_skin"}:
                cli.error("需要 face_skin 或下颌交界选区")
        return send("pipeline",payload)
    if not a.profile and not a.preset:
        return current
    if a.revision is None:
        cli.error("pass --revision from pipeline")
    if a.preset:
        match=next((p for p in send("presets") if p["name"]==a.preset),None)
        if match is None:
            raise ValueError("当前工程中没有此预设")
        params=match["params"]
    else:
        doc=json.loads(a.profile.read_text(encoding="utf-8-sig"))
        if not isinstance(doc,dict) or doc.get("engine")!="m1.4" or not all(
                isinstance(doc.get(k),dict) for k in ("base","parameters")):
            raise ValueError("需要 m1.4 全局配方")
        params={**doc["base"],**doc["parameters"]}
    return send("pipeline",dict(action="profile",id=a.id,revision=a.revision,params=params))


def color_command(argv):
    """The same project-scoped protocol is available without the review page."""
    import color_agent
    cli=argparse.ArgumentParser(description="Headless color grading, luminance masks and versioned review")
    cli.add_argument("action",choices=("describe",*color_agent.ACTIONS))
    cli.add_argument("--port",type=int,default=8765)
    cli.add_argument("--project",default=workspaces.DEFAULT)
    cli.add_argument("--id")
    cli.add_argument("--revision",type=int)
    cli.add_argument("--plan",type=Path)
    cli.add_argument("--draft")
    cli.add_argument("--owner")
    cli.add_argument("--request-id")
    cli.add_argument("--run")
    cli.add_argument("--out",type=Path,help="parent folder for a new evidence directory")
    a=cli.parse_args(argv)
    if a.action=="describe":
        return color_agent.describe()
    if not a.id or not re.fullmatch("[0-9a-f]{24}",a.id):
        raise ValueError("pass --id from the photo catalog")
    for key in ("plan","owner","draft","request_id","run","revision"):
        if getattr(a,key) is not None and key not in color_agent.required(a.action):
            raise ValueError(f"{a.action} does not take --{key.replace('_','-')}")
    data=dict(id=a.id,action=a.action)
    if "revision" in color_agent.required(a.action):
        if a.revision is None:
            raise ValueError("pass --revision from color open")
        data["revision"]=a.revision
    if a.action in ("inspect","analyze","preview","simulate","compare"):
        if a.action in ("preview","simulate","compare") and not a.plan:
            raise ValueError(a.action+" needs --plan")
        data["plan"]=json.loads(a.plan.read_text(encoding="utf-8-sig")) if a.plan else {"scope":{"whole":True}}
    if a.action in ("evaluate","accept","cancel","analyze-draft"):
        if not a.draft or not a.owner:
            raise ValueError("pass --draft and --owner from preview")
        data.update(draft=a.draft,owner=a.owner)
    if a.action=="replay":
        if not a.run:
            raise ValueError("pass --run from export")
        data["run"]=a.run
    if a.action in color_agent.WRITES:
        data["request_id"]=a.request_id or uuid.uuid4().hex
    result=call(a.port,"color",data,project=a.project)
    if "request_id" in data:
        result["request_id"]=data["request_id"]
    if "files" in result:
        root=a.out or DATABASE.parent.parent/"agent-color"/a.project
        root.mkdir(parents=True,exist_ok=True)
        dest=Path(tempfile.mkdtemp(dir=root))
        result["artifacts"]={}
        for name,encoded in result.pop("files").items():
            if (not re.fullmatch(r"(?:c[1-4]-)?(?:before|after)(?:\.jpg|-crop\.png)",name)
                    and not re.fullmatch(r"analysis-(current|reference)-[0-3]\.png",name)):
                raise ValueError("unexpected artifact")
            path=dest/name
            path.write_bytes(base64.b64decode(encoded,validate=True))
            result["artifacts"][name]=str(path.resolve())
        if a.action=="compare":
            result["decision"]=str((dest/"decision.json").resolve())
            (dest/"decision.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
            if result["winner_plan"]:
                (dest/"winner.json").write_text(json.dumps(result["winner_plan"],indent=2),encoding="utf-8")
    return result


def package_command(argv):
    p=argparse.ArgumentParser(description="Transfer one photo project without replacing existing data")
    p.add_argument("action",choices=["export","import"])
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--project",default=workspaces.DEFAULT)
    p.add_argument("--id")
    p.add_argument("file",type=Path)
    a=p.parse_args(argv)
    if a.file.suffix.lower()!=".cvproj":
        p.error("use a .cvproj file")
    path=workspaces.prefix(a.project)+"/api/package"
    headers={"X-Desk":"1"}
    conn=HTTPConnection("127.0.0.1",a.port,timeout=600)
    try:
        if a.action=="export":
            if not re.fullmatch("[a-f0-9]{24}",a.id or ""):
                p.error("export requires a photo --id")
            if a.file.exists():
                raise ValueError("目标文件已存在，未覆盖")
            conn.request("GET",path+"/"+a.id,headers=headers)
            response=conn.getresponse()
            if response.status!=200:
                raise ValueError(json.loads(response.read())["error"])
            with tempfile.TemporaryDirectory(dir=a.file.parent) as temp:
                dest=Path(temp)/"photo.cvproj"
                with dest.open("xb") as out:
                    shutil.copyfileobj(response,out)
                if dest.stat().st_size!=int(response.getheader("Content-Length")):
                    raise ValueError("工程包下载不完整")
                os.link(dest,a.file)
            return dict(file=str(a.file),bytes=a.file.stat().st_size)
        if a.id:
            p.error("import reads the photo ID from the package")
        headers["Content-Length"]=str(a.file.stat().st_size)
        with a.file.open("rb") as stream:
            conn.request("POST",path,stream,headers)
        response=conn.getresponse()
        result=json.loads(response.read())
        if response.status!=200:
            raise ValueError(result.get("error","工程导入失败"))
        return dict(id=result["id"],project=a.project)
    finally:
        conn.close()


def cache_command(argv):
    p=argparse.ArgumentParser(description="Report or clear reproducible workspace previews")
    p.add_argument("action",choices=["status","clear"])
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--project",default=workspaces.DEFAULT)
    a=p.parse_args(argv)
    return call(a.port,"cache",dict(action="clear") if a.action=="clear" else None,project=a.project)


def photos_command(argv):
    p=argparse.ArgumentParser(description="Inspect or recover a workspace photo group")
    p.add_argument("action",choices=["list","inspect","trash","restore"])
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--project",default=workspaces.DEFAULT)
    p.add_argument("--id")
    p.add_argument("--token",help="current token returned by inspect, required for trash")
    a=p.parse_args(argv)
    if (a.action=="list")!=(a.id is None) or (a.action=="trash")!=(a.token is not None):
        p.error("supply --id except for list, and --token only for trash")
    data=None if a.action=="list" else dict(id=a.id,action=a.action,token=a.token)
    result=call(a.port,"photos",data,project=a.project)
    if a.action in ("trash","restore"):
        return dict(action=a.action,ids=result["ids"])
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--project",default=workspaces.DEFAULT)
    p.add_argument("--id")
    p.add_argument("--selection")
    p.add_argument("--part",help="automatic region or point")
    p.add_argument("--point",nargs=2,type=float,action="append")
    p.add_argument("--negative",nargs=2,type=float,action="append")
    p.add_argument("--candidate",type=int,choices=range(3))
    p.add_argument("--mask",help="existing protection revision")
    p.add_argument("--from-selection",help="inherit settings and protection from a saved same-photo selection")
    p.add_argument("--save-as",help="save the region using the photo's initial settings")
    p.add_argument("--layers",type=Path,help="ordered JSON array of selection and adjust objects")
    for k in CONTROLS:
        p.add_argument("--"+k,type=int,default=0)
    p.add_argument("--export",action="store_true")
    try:
        if sys.argv[1:2]==["color"]:
            result=color_command(sys.argv[2:])
        elif sys.argv[1:2]==["package"]:
            result=package_command(sys.argv[2:])
        elif sys.argv[1:2]==["cache"]:
            result=cache_command(sys.argv[2:])
        elif sys.argv[1:2]==["photos"]:
            result=photos_command(sys.argv[2:])
        elif sys.argv[1:2]==["pipeline"]:
            result=pipeline_command(sys.argv[2:])
        elif sys.argv[1:2] in (["active"],["adjust"]):
            result=task_command(sys.argv[1:])
        else:
            result=run(p.parse_args())
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,sqlite3.Error) as exc:
        if sys.argv[1:2]==["color"]:
            print(json.dumps(dict(ok=False,error=str(exc),
                  recovery="Check the service, project and plan. Reopen the photo and preview again if stale."),
                  ensure_ascii=False),file=sys.stderr)
            sys.exit(2)
        p.error(str(exc))
