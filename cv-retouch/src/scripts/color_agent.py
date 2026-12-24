"""Headless Agent color transactions. The owning Desk lock serializes each call."""
import base64
from collections import OrderedDict
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import re
import sqlite3
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
import uuid

import numpy as np
from PIL import Image

import agent_review
import color_metrics as metrics
import color_ops
import local_grade
import portrait_perception as perception
import style_m14 as m14
from region_grade import LABELS
from retouch_core import check

TTL=1800
MAX_DRAFTS=4
ACTIONS=("open","inspect","analyze","analyze-draft","simulate","compare","preview","evaluate","accept","cancel","undo","redo","export","replay")
WRITES=("accept","cancel","undo","redo","export")
EXTRA_FIELDS={"inspect":{"plan"},"analyze":{"plan"},"analyze-draft":{"draft","owner"},
              "preview":{"plan"},"simulate":{"plan"},"compare":{"plan"},"replay":{"run"},
              "evaluate":{"draft","owner"},"cancel":{"draft","owner"},"accept":{"draft","owner"}}


def required(action):
    names={"action","id"} | EXTRA_FIELDS.get(action,set())
    if action not in ("open","replay","cancel"):
        names.add("revision")
    if action in WRITES:
        names.add("request_id")
    return names


def describe():
    return dict(**color_ops.describe(), actions={a:sorted(required(a)) for a in ACTIONS}, regions=LABELS,
                review=dict(read_only=["simulate","compare"],max_trials=agent_review.MAX_TRIALS,
                            target=dict(metric=agent_review.METRICS,delta=[-255,255],tolerance=[0,255])),
                perception=dict(version=perception.VERSION,read_only=["analyze","analyze-draft"],
                                reference={"analyze":"original","analyze-draft":"confirmed composition"},
                                coordinates="oriented native pixels, x/y, exclusive right/bottom"),
                scope_one_of=[{"whole":True},{"region":"<region>"},{"selection":"<id>"}],
                protect="list of semantic region names or saved selection IDs, any positive weight locks",
                limits={name:"integer >= 0, pixels" for name in metrics.LIMITS},
                max_layers=local_grade.MAX_LAYERS, draft_seconds=TTL,max_drafts=MAX_DRAFTS)


def resolve_grid(desk,key,plan,labels,excluded):
    scope=plan.get("scope")
    check(isinstance(scope,dict) and len(scope)==1,"specify exactly one scope")
    if "region" in scope:
        check(scope["region"] in LABELS,"unknown region")
        grid=np.where(labels==LABELS.index(scope["region"]),255,0).astype(np.uint8)
    elif "selection" in scope:
        _,grid=desk.selection(key,scope["selection"])
    else:
        check(scope.get("whole") is True,"explicit whole=true required")
        grid=np.full(labels.shape,255,np.uint8)
    protected=np.zeros_like(labels,bool) if excluded is None else excluded.copy()
    refs=plan.get("protect",[])
    check(isinstance(refs,list) and len(refs)<=16,"invalid protection list")
    for ref in refs:
        if ref in LABELS:
            protected |= labels==LABELS.index(ref)
        else:
            protected |= desk.selection(key,ref)[1]>0
    grid[protected]=0
    check(grid.any(),"empty or fully protected scope")
    return grid,protected


def compose(desk,flow,view):
    job=flow.job(view)
    rows=flow.enabled(view)
    frame,skin=desk.local_frame(job,desk.exclusion(job))
    if rows:
        _,local,_=desk.local_job(dict(id=flow.key,layers=rows),baseline=job)
        for grid,info in local:
            local_grade.apply(frame,grid,info["adjust"],skin)
    return frame


def pixel_digest(path):
    with Image.open(path) as img:
        return hashlib.sha256(np.asarray(img)).hexdigest()


def analyze(desk,flow,view,data,draft):
    stamp=desk.layer_stamp(flow.key)
    src,path,_=desk.paths[flow.key]
    rec,(labels,weight)=m14.frozen(path,m14.metadata(src)[0],m14.VERSION)
    if draft is None:
        plan=data["plan"]
        check(isinstance(plan,dict) and plan.keys()<={"scope","protect"},"analysis accepts only scope and protect")
        grid,_=resolve_grid(desk,flow.key,plan,labels,desk.exclusion(flow.job(view)))
        frame=compose(desk,flow,view)
        reference=m14.load(src,False)
        kind="original"
    else:
        plan=draft["summary"]
        grid=np.frombuffer(base64.b64decode(draft["weights"]),np.uint8).reshape(1024,1024)
        reference=compose(desk,flow,view)
        check(hashlib.sha256(reference).hexdigest()==plan["metrics"]["baseline_sha256"],"baseline mismatch")
        frame=reference.copy()
        local_grade.apply(frame,grid,plan["adjust"])
        check(hashlib.sha256(frame).hexdigest()==plan["metrics"]["pixel_sha256"],"draft pixel mismatch")
        kind="confirmed"
    report=perception.analyze(frame,grid,labels,weight,rec,reference)
    report["suggestions"]=perception.suggestions(report)
    crops,files=perception.crops(frame,reference,grid,report)
    check(stamp==desk.layer_stamp(flow.key),"source changed during inspection")
    return dict(version=perception.VERSION,project=desk.project["id"],id=flow.key,recipe=flow.scope[1],
                revision=view["revision"],draft=data.get("draft"),reference=kind,
                pixel_sha256=hashlib.sha256(frame).hexdigest(),scope=plan["scope"],
                protect=plan.get("protect",[]),mask=view["mask"],report=report,crops=crops,files=files,
                limitations=["Review flags are heuristics, not edit instructions.",
                             "Light, makeup, occlusion and segmentation can affect measurements.",
                             "Texture includes noise. Hue separation is not an aesthetic score."])


def replay(desk,flow,run):
    check(isinstance(run,str) and re.fullmatch("[a-f0-9]{32}",run),"invalid export ID")
    with closing(sqlite3.connect(desk.db)) as con:
        row=con.execute("SELECT photo,recipe FROM project_exports WHERE run=?",(run,)).fetchone()
    check(row==flow.scope,"export does not belong to this photo and recipe")
    folder=desk.store/"exports"/run
    expected=pixel_digest(folder/"retouched.png")
    with tempfile.TemporaryDirectory(dir=desk.store) as tmp:
        out=Path(tmp)/"replay"
        result=m14.main(SimpleNamespace(command="replay",input=desk.paths[flow.key][0],
                                        recipe=folder/"recipe.json",out=out,full=True))
        check(result["full_written"],"replay failed quality checks")
        actual=pixel_digest(out/"retouched.png")
    check(actual==expected,"replay differs from export")
    return dict(run=run,matched=True,pixel_sha256=actual)


class ColorAgent:
    def __init__(self,desk,proxy):
        self.desk=desk
        self.proxy=proxy
        self.drafts=OrderedDict()
        self.receipts=OrderedDict()

    def dispatch(self,data):
        action=data["action"]
        key=data["id"]
        check(action in ACTIONS and key in self.desk.items,"invalid action or photo")
        check(set(data)==required(action),f"{action} expects {sorted(required(action))}")
        flow=self.desk.pipeline(key)
        if action=="open":
            item=self.desk.items[key]
            view=self.desk.process_steps(dict(id=key,action="open",params={**item["base"],**item["params"]}))
            return dict(view,project=self.desk.project["id"])
        if action=="replay":
            return replay(self.desk,flow,data["run"])
        if action in WRITES:
            token=data.get("request_id")
            check(isinstance(token,str) and 1<=len(token)<=100,"request_id required")
            signature=hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode()).digest()
            if token in self.receipts:
                old,result=self.receipts[token]
                check(old==signature,"request_id reused with different arguments")
                return deepcopy(result)
        for uid,d in list(self.drafts.items()):
            if time.monotonic()-d["created"]>TTL:
                del self.drafts[uid]
        result=self.execute(flow,action,data)
        if action in WRITES:
            self.receipts[token]=(signature,deepcopy(result))
            if len(self.receipts)>128:
                self.receipts.popitem(last=False)
        return result

    def execute(self,flow,action,data):
        desk=self.desk
        if action in ("accept","evaluate","cancel","analyze-draft"):
            uid=data["draft"]
            draft=self.drafts.get(uid)
            check(draft and draft["owner"]==data.get("owner") and draft["scope"]==flow.scope,
                  "invalid, closed or expired draft")
            if action=="cancel":
                del self.drafts[uid]
                return dict(draft=uid,status="cancelled")
            check(data.get("revision")==draft["revision"],"draft revision mismatch")
            check(desk.layer_stamp(flow.key)==draft["stamp"],"source or recipe files changed")
        state=flow.current(data.get("revision"))
        view=flow.view(state)
        if action in ("analyze","analyze-draft"):
            return analyze(desk,flow,view,data,draft if action=="analyze-draft" else None)
        if action=="evaluate":
            return deepcopy(draft["summary"])
        if action=="accept":
            report=draft["summary"]["metrics"]
            check(report["passed"] and report["changed"]>0,"no change or failed constraints")
            check(len(view["layers"])<local_grade.MAX_LAYERS,"layer limit reached")
            name="Agent color"
            frozen=desk.selection_record(dict(flow.job(view),name=name,weights=draft["weights"]))
            check(frozen[2]==flow.scope[1],"recipe changed")
            node=dict(name=name,selection=frozen[0],adjust=draft["summary"]["adjust"],enabled=True,
                      color_scope=draft["summary"]["scope"],draft=uid)
            state["steps"]["layers"].append(node)
            new=flow.write(state,state["steps"],name,selection=frozen)
            del self.drafts[uid]
            return dict(draft=uid,status="accepted",revision=new["revision"],
                        selection=frozen[0],pixel_sha256=report["pixel_sha256"])
        if action in ("undo","redo"):
            return flow.mutate(data)
        if action=="export":
            result=flow.render(data,self.proxy)
            result["pixel_sha256"]=pixel_digest(desk.store/"exports"/result["run"]/"retouched.png")
            return result
        plan=data["plan"]
        check(isinstance(plan,dict),"plan must be an object")
        allowed={"scope","protect"}
        adjust=None
        if action in ("preview","simulate","compare"):
            allowed.update(("steps","limits"))
            if action=="compare":
                allowed.add("target")
                agent_review.validate_target(plan.get("target"))
            check(len(view["layers"])<local_grade.MAX_LAYERS,"layer limit reached")
            adjust=dict(color=color_ops.VERSION,steps=plan.get("steps"))
            adjust["steps"]=color_ops.validate(adjust)
        check(plan.keys()<=allowed,"unknown plan fields")
        limits=plan.get("limits",{})
        check(isinstance(limits,dict) and limits.keys()<=set(metrics.LIMITS)
              and all(type(n) is int and n>=0 for n in limits.values()),"invalid limits")
        stamp=desk.layer_stamp(flow.key)
        path=desk.paths[flow.key][1]
        labels,_=m14.restore_maps(path,m14.read(path)["maps"])
        grid,protected=resolve_grid(desk,flow.key,plan,labels,desk.exclusion(flow.job(view)))
        before=compose(desk,flow,view)
        summary=dict(id=flow.key,project=desk.project["id"],recipe=flow.scope[1],
                     revision=state["revision"],scope=plan["scope"],protect=plan.get("protect",[]),
                     mask=view["mask"],grid_sha256=hashlib.sha256(grid).hexdigest())

        def render(steps):
            after=None
            if steps:
                after=before.copy()
                local_grade.apply(after,grid,dict(color=color_ops.VERSION,steps=steps))
            report=metrics.measure(before,after,grid,protected,labels,limits,steps)
            evidence=metrics.evidence(before,after,grid,self.proxy,report.get("review_center"))
            check(stamp==desk.layer_stamp(flow.key),"source changed during render")
            return report,evidence

        if action=="compare":
            return dict(summary,**agent_review.compare(plan,adjust["steps"],render))
        report,evidence=render(adjust["steps"] if adjust else None)
        summary.update(metrics=report,box=evidence["box"])
        if action=="preview":
            uid,owner=uuid.uuid4().hex,uuid.uuid4().hex
            summary.update(draft=uid,adjust=adjust,limits=limits,status="preview")
            self.drafts[uid]=dict(owner=owner,scope=flow.scope,stamp=stamp,created=time.monotonic(),
                                  weights=base64.b64encode(grid).decode("ascii"),revision=state["revision"],
                                  summary=deepcopy(summary))
            if len(self.drafts)>MAX_DRAFTS:
                self.drafts.popitem(last=False)
            summary["owner"]=owner
        return dict(summary,files=evidence["files"])
