"""Promote a reviewed skin exposure run to an ordinary revision-bound local layer."""
import base64
import hashlib
import json
import re

import agent_notebook as nb
import agent_timeline as timeline
import color_agent
import local_grade
import portrait_pipeline as pp
import style_m14 as m14
from retouch_core import check


def commit(desk, request):
    fields = {"id","revision","run","origin","pixel_sha256"}
    check(set(request) == fields, "unexpected commit fields")
    key, rev, run = request["id"], request["revision"], request["run"]
    check(type(rev) is int and rev >= 0 and isinstance(run,str)
          and re.fullmatch("[0-9a-f]{32}",run), "invalid run or revision")
    with desk.lock:
        flow = desk.pipeline(key)
        binding = dict(id=key, revision=rev, recipe=flow.scope[1],
                       project=desk.project["id"], runtime=nb.RUNTIME)
        receipt = timeline.digest([binding, request])
        state = flow.read()
        check(state is not None, "missing base")
        if state["revision"] == rev+1:
            layers = state["steps"]["layers"]
            if layers and layers[-1].get("skin_receipt") == receipt:
                return dict(status="already_committed", revision=rev+1, selection=layers[-1]["selection"],
                            pixel_sha256=request["pixel_sha256"])
        check(state["revision"] == rev and timeline.snapshot(desk,binding) == request["origin"], "stale_base")
        view = flow.view(state)
        check(len(view["layers"]) < local_grade.MAX_LAYERS, "layer limit reached")
        with desk.timeline.guard:
            status = desk.timeline.get(key,run)
            check(status["state"]=="completed" and status["origin"]==request["origin"]
                  and all(status[k]==v for k,v in binding.items()), "stale run")
            book = desk.timeline.get(key,run,"book")
            outputs = desk.timeline.get(key,run,"review")["outputs"]
        action, plan = nb.compile_cell(nb.sources(book),"review")
        check(action=="proof" and len(plan.get("steps",[]))==1,"unsupported_commit")
        step = plan["steps"][0]
        pp.validate(plan)
        check(set(step)=={"op","exposure","prevent_clipping"} and step["op"]=="local"
              and step["prevent_clipping"] is True and plan.get("limits")=={"max_new_clipped":0}
              and pp.selection_id(plan["scope"].get("selection")) and len(plan["protect"])==3
              and all(pp.selection_id(s) for s in plan["protect"])
              and len(set(plan["protect"]+[plan["scope"]["selection"]]))==4,"unsupported_commit")
        report = json.loads(outputs[0]["data"]["text/plain"])
        metrics = report["metrics"]
        check(metrics["passed"] and metrics["changed"]>0 and metrics["new_clipped"]==0
              and metrics["protected_changed"]==metrics["outside_changed"]==0
              and metrics["pixel_sha256"]==request["pixel_sha256"], "unverified candidate")
        job = flow.job(view)
        path = desk.paths[key][1]
        labels,_ = m14.restore_maps(path,m14.read(path)["maps"])
        grid,_ = color_agent.resolve_grid(desk,key,plan,labels,desk.exclusion(job))
        check(report["step_grid_sha256"]==[hashlib.sha256(grid).hexdigest()], "changed mask")
        frame = color_agent.compose(desk,flow,view)
        check(hashlib.sha256(frame).hexdigest()==metrics["baseline_sha256"], "baseline mismatch")
        adjust = dict(exposure=step["exposure"], warmth=0, saturation=0, headroom=True)
        local_grade.apply(frame,grid,adjust)
        check(hashlib.sha256(frame).hexdigest()==metrics["pixel_sha256"], "pixel mismatch")
        name = f'Agent 肤色曝光 {step["exposure"]:+d}'
        record = desk.selection_record(dict(job,name=name,weights=base64.b64encode(grid).decode("ascii")))
        state["steps"]["layers"].append(dict(name=name,selection=record[0],adjust=adjust,
                                             enabled=True,skin_receipt=receipt))
        check(timeline.snapshot(desk,binding)==request["origin"], "stale_base")
        saved = flow.write(state,state["steps"],name,selection=record)
        return dict(status="committed", revision=saved["revision"], selection=record[0],
                    pixel_sha256=metrics["pixel_sha256"])
