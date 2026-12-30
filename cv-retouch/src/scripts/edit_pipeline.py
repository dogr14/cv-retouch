"""Photo-scoped, immutable edit revisions. Called under the owning Desk lock."""
import base64
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
import sqlite3

import local_grade
from retouch_core import check


def initialize(con):
    for table in ("edit_steps","portrait_steps"):
        con.execute(f"""CREATE TABLE IF NOT EXISTS {table}(
            photo TEXT, recipe TEXT, rev INTEGER, parent INTEGER, label TEXT,
            created TEXT, payload TEXT, future TEXT, PRIMARY KEY(photo,recipe,rev))""")


class Revisions:
    table="edit_steps"

    def __init__(self,desk,key):
        self.desk=desk
        self.key=key
        self.scope=(key,desk.selection_recipe(key))

    def read(self,rev=None):
        sql=f"SELECT rev,parent,payload,future FROM {self.table} WHERE photo=? AND recipe=?"
        with closing(sqlite3.connect(self.desk.db)) as con:
            if rev is None:
                row=con.execute(sql+" ORDER BY rev DESC LIMIT 1",self.scope).fetchone()
            else:
                check(type(rev) is int and rev>=0,"无效处理版本")
                row=con.execute(sql+" AND rev=?",(*self.scope,rev)).fetchone()
                check(row,"找不到该处理版本")
        if not row:
            return None
        return dict(revision=row[0],parent=row[1],steps=json.loads(row[2]),future=json.loads(row[3]))

    def history(self):
        with closing(sqlite3.connect(self.desk.db)) as con:
            rows=con.execute(f"""SELECT rev,label,created FROM {self.table}
                WHERE photo=? AND recipe=? ORDER BY rev DESC""",self.scope)
            return [dict(revision=i,label=n,created=t) for i,n,t in rows]

    def write(self,old,steps,label,parent=-1,future=None,*,selection=None):
        rev=old["revision"]+1 if old else 0
        if old and parent==-1:
            parent=old["revision"]
        if not old:
            parent=None
        with closing(sqlite3.connect(self.desk.db)) as con:
            try:
                if selection is not None:
                    check(selection[1:3]==self.scope,"selection scope mismatch")
                    con.execute("INSERT OR IGNORE INTO selections VALUES(?,?,?,?,?,?)",selection)
                con.execute(f"INSERT INTO {self.table} VALUES(?,?,?,?,?,?,?,?)",
                    (*self.scope,rev,parent,label,datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     json.dumps(steps),json.dumps(future or [])))
                con.commit()
            except sqlite3.IntegrityError:
                raise ValueError("处理记录已更新，请重新载入") from None
        if self.table=="edit_steps":
            self.desk.proofs.close(self.key)
        return self.read(rev)

    def current(self,expected):
        state=self.read()
        check(state and type(expected) is int and state["revision"]==expected,"处理记录已变化，请重新载入照片")
        return state

class Pipeline(Revisions):
    def view(self,state):
        steps=state["steps"]
        params={}
        for node in steps["cv"]:
            params.update(node["values"] if node["enabled"] else dict.fromkeys(node["values"],0))
        return dict(id=self.key,recipe=self.scope[1],revision=state["revision"],
                    undo=state["parent"] is not None,redo=bool(state["future"]),
                    params=params,**steps)

    def start(self,params,mask,legacy,base_keys):
        state=self.read()
        if state:
            return self.view(state)
        self.desk.exclusion(dict(id=self.key,mask=mask))
        cv=[dict(name=name,enabled=True,values={k:v for k,v in params.items() if (k in base_keys)==base})
            for name,base in (("全身肤质",True),("面部细节",False))]
        layers=[]
        if legacy:
            job,rows,_=self.desk.local_job(dict(id=self.key,layers=legacy))
            check(job["params"]==params and job["mask"]==mask,"旧图层与当前基准不同，请检查旧草稿")
            layers=[dict(selection=r["selection"],adjust=r["adjust"],name=r["name"],enabled=True,legacy=True)
                    for _,r in rows]
        return self.view(self.write(None,dict(cv=cv,mask=mask,layers=layers),"导入旧图层" if layers else "初始处理"))

    def job(self,view):
        return dict(id=self.key,mask=view["mask"],params=view["params"])

    @staticmethod
    def enabled(view):
        return [dict(selection=r["selection"],adjust=r["adjust"]) for r in view["layers"] if r["enabled"]]

    def handoff(self,rev,layers):
        view=self.view(self.current(rev))
        check(isinstance(layers,list) and layers and layers[:-1]==self.enabled(view),"交接图层与当前版本不符")
        check(len(view["layers"])<local_grade.MAX_LAYERS,"已达 8 层，请移除不需要的步骤")
        return self.job(view)

    def accept(self,task):
        state=self.current(task.pipeline_revision)
        state["steps"]["layers"].append(dict(selection=task.selection,name=task.name,
             adjust=task.history[-1],enabled=True,task=task.uid,draft=task.version))
        return self.view(self.write(state,state["steps"],"Agent · "+task.name))

    def profile(self,data,params):
        state=self.current(data.get("revision"))
        for node in state["steps"]["cv"]:
            node["values"]={k:params[k] for k in node["values"]}
            node["enabled"]=True
        return self.view(self.write(state,state["steps"],"Agent · 更新全局配方"))

    def face_layer(self,state,step,selection):
        """Validate live evidence and preflight the exact stack before committing a revision."""
        import color_agent
        import face_guard
        import face_slim
        import style_m14 as m14
        face_slim.validate(step)
        view=self.view(state)
        layers=view["layers"]
        existing=next((row for row in layers if "face_slim" in row["adjust"]),None)
        check(existing is not None or len(layers)<local_grade.MAX_LAYERS,"已达 8 层")
        desk=self.desk
        src,path,_=desk.paths[self.key]
        rec,(labels,_)=m14.frozen(path,m14.metadata(src)[0],m14.VERSION)
        ctx=face_guard.for_step(path,rec,src,step)
        job=self.job(view)
        contact="boundary" in step
        check((selection is not None)==contact,"下颌交界必须使用保存的小范围选区")
        scope=dict(selection=selection) if contact else dict(region="face_skin")
        grid,_=color_agent.resolve_grid(desk,self.key,dict(scope=scope),labels,desk.exclusion(job))
        grid=face_guard.face_grid(labels,grid,contact)
        name="自然瘦脸"
        record=None
        if not contact:
            record=desk.selection_record(dict(**job,name=name,weights=base64.b64encode(grid).decode()))
            selection=record[0]
        new=dict(selection=selection,adjust=dict(face_slim=step,context=ctx),name=name,enabled=True)
        if existing is not None:
            existing.update(new)
        else:
            layers.append(new)
        excluded=desk.exclusion(job)
        frame,skin=desk.local_frame(job,excluded)
        for row in self.enabled(view):
            if "face_slim" in row["adjust"]:
                stats=face_slim.render(frame,grid,ctx,step)
            else:
                _,(mask,info),_=desk.local_job(dict(id=self.key,**row),baseline=job)
                local_grade.apply(frame,mask,info["adjust"],skin)
        saved=self.write(state,state["steps"],"调整 · "+name if existing else "添加 · "+name,selection=record)
        return dict(self.view(saved),geometry=stats)

    def mutate(self,data):
        state=self.current(data.get("revision"))
        action=data.get("action")
        steps=state["steps"]
        if action=="edit_skin_exposure":
            index=data.get("index")
            check(type(index) is int and 0<=index<len(steps["layers"]),"图层不存在")
            node=steps["layers"][index]
            check(node.get("skin_receipt") and node["adjust"].get("headroom") is True,
                  "请选择 Agent 肤色曝光层")
            adjust=dict(node["adjust"],exposure=data.get("exposure"))
            local_grade.validate(adjust)
            check(adjust!=node["adjust"],"曝光值未变化")
            name=f'Agent 肤色曝光 {adjust["exposure"]:+d}'
            node.update(name=name,adjust=adjust)
            return self.view(self.write(state,steps,"调整 · "+name))
        if action=="face_slim":
            return self.face_layer(state,data.get("step"),data.get("selection"))
        if action in ("undo","redo","restore"):
            future=state["future"]
            if action=="undo":
                target=state["parent"]
                check(target is not None,"没有可撤销的步骤")
                future.append(state["revision"])
            elif action=="redo":
                check(future,"没有可重做的步骤")
                target=future.pop()
            else:
                target=data.get("target")
                check(type(target) is int,"无效处理版本")
            previous=self.read(target)
            label={"undo":"撤销","redo":"重做","restore":"恢复"}[action]+" · V"+str(target)
            if action=="restore":
                return self.view(self.write(state,previous["steps"],label))
            parent=previous["parent"] if action=="undo" else state["revision"]
            return self.view(self.write(state,previous["steps"],label,parent,future))
        if action in ("add_tool","edit_tool"):
            p=data.get("adjust")
            local_grade.validate_tool(p)
            nodes=steps["layers"]
            name=local_grade.TOOLS[p["tool"]]
            if action=="add_tool":
                check(len(nodes)<local_grade.MAX_LAYERS,"已达 8 层")
                selection=data.get("selection")
                _,local,_=self.desk.local_job(dict(id=self.key,selection=selection,adjust=p),
                                              baseline=self.job(self.view(state)))
                check(local[0].any(),"选区已被完全保护")
                nodes.append(dict(selection=selection,adjust=p,name=name,enabled=True))
                label="添加 · "+name
            else:
                i=data.get("index")
                check(type(i) is int and 0<=i<len(nodes) and "tool" in nodes[i]["adjust"],"无效工具层")
                nodes[i].update(adjust=p,name=name)
                label="调整 · "+name
        elif action=="protect":
            mask=data.get("mask")
            self.desk.exclusion(dict(id=self.key,mask=mask))
            steps["mask"]=mask
            label="更新保护层"
        else:
            kind=data.get("kind")
            check(kind in ("cv","layers"),"未知步骤类型")
            nodes=steps[kind]
            i=data.get("index")
            check(type(i) is int and 0<=i<len(nodes),"步骤不存在")
            node=nodes[i]
            if action=="toggle":
                check(kind!="cv" or i==0 or self.desk.items[self.key]["detail"],"面部细节已锁定")
                node["enabled"]=not node["enabled"]
                label="启用" if node["enabled"] else "停用"
            elif action=="move" and kind=="layers":
                target=data.get("target")
                check(type(target) is int and 0<=target<len(nodes),"目标位置无效")
                nodes.insert(target,nodes.pop(i))
                label="移动"
            elif action=="remove" and kind=="layers":
                nodes.pop(i)
                label="移除"
            else:
                raise ValueError("不支持的处理操作")
            label+=" · "+node["name"]
        return self.view(self.write(state,steps,label))

    def render(self,data,proxy):
        view=self.view(self.current(data.get("revision")))
        layers=self.enabled(view)
        job=self.job(view)
        local=None
        if layers:
            _,local,excluded=self.desk.local_job(dict(id=self.key,layers=layers),baseline=job)
        else:
            excluded=self.desk.exclusion(job)
        if data["action"]=="proof" or "proof_token" in data:
            import delivery_proof
            import export_image
            preview=data["action"]=="proof"
            if preview:
                options=delivery_proof.options(data)
            else:
                check(data["action"]=="export" and data.keys()=={"id","revision","action","spec","proof_token"},
                      "复用打样需要当前版本和完整导出规格")
            job["spec"]=export_image.validate(data["spec"])
            if "proof_token" in data:
                entry=self.desk.proofs.require(view,job["spec"],data["proof_token"])
                if not preview:
                    result=self.desk.finish_export(self.key,entry.stage,entry.manifest)
                    self.desk.proofs.close()
                    return dict(result,reused_proof=True,delivery_sha256=entry.delivery_sha256)
                summary=delivery_proof.inspect(entry.stage,entry.manifest,**options)
                summary.update(entry.summary(),reused_proof=True)
            else:
                summary=self.desk.export(job,local,proof=options,retain=view if data.get("retain") else None)
            if "proof_token" in summary:
                # Return the reusable request. An implicit working space must
                # remain implicit for the original ICC path in older recipes.
                summary["spec"]=job["spec"]
            return dict(summary,id=self.key,revision=view["revision"])
        if data["action"]=="export":
            if "spec" in data:
                job["spec"]=data["spec"]
            return self.desk.export(job,local)
        if not layers:
            return dict(image=None)
        frame,skin=self.desk.local_frame(job,excluded)
        # A preview needs no full-frame copy or aggregate changed-pixel count.
        for grid,info in local:
            local_grade.apply(frame,grid,info["adjust"],skin)
        buf=BytesIO()
        proxy(frame,buf,2400)
        return dict(image=base64.b64encode(buf.getvalue()).decode("ascii"))
