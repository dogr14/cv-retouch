"""Persistent project-local CV runs. No image data in progress responses."""
from collections import deque
from contextlib import closing, ExitStack
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
import uuid
import zlib

import psutil

import agent_notebook as nb
import beauty_warp
import color_ops
import portrait_perception
from region_grade import LABELS
from retouch_core import check

ENGINE=("timeline/1",nb.RUNTIME,color_ops.VERSION,portrait_perception.VERSION)
LIVE=("queued","running","stopping")
DONE=("completed","cached")
MAX_PENDING=8

STATES={"completed":"完成","cached":"复用缓存","cancelled":"已取消","failed":"失败",
        "skipped":"已跳过","interrupted":"服务中断","outside":"不在本次运行范围"}


def review_record(book,status):
    """Turn a timeline snapshot into a read-only, offline review document."""
    def note(key,text):
        return dict(id="note-"+key,cell_type="markdown",metadata={},source=text)

    title={"baseline":"底图检查","analysis":"图像分析","review":"最终检查与对比"}
    summary=book["metadata"]["run"]
    heading=(f"# 精修记录 · {STATES[status['state']]}\n\n"
             f"{status['created']} · 版本 {status['revision']} · 完成 {summary['done']} / {summary['total']}\n\n"
             f"照片 `{status['id']}` · 运行 `{status['run']}`")
    if status.get("error"):
        summary["error"]=status["error"]
        heading+="\n\n错误信息\n\n    "+status["error"].replace("\n","\n    ")
    cells=[note("summary",heading)]
    for i,cell in enumerate(book["cells"],1):
        key=cell["id"]
        row=cell["metadata"].get("changzhao",{})
        label=title.get(key,key)
        if key.startswith("step-"):
            step=json.loads(cell["source"]).get("step",{})
            label=re.sub(r"[^\w-]","",str(step.get("op",key)))[:60]
        text=f"## {i:02d} · {label} · {STATES[row.get('state','outside')]}"
        if "elapsed" in row:
            text+=f" · {row['elapsed']} 秒"
        cells.extend((note(key,text),cell))
    return dict(book,cells=cells)


def digest(data):
    raw=json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def snapshot(desk,binding):
    key=binding["id"]
    flow=desk.pipeline(key)
    check(flow.scope[1]==binding["recipe"],"配方已变化")
    view=flow.view(flow.current(binding["revision"]))
    for row in flow.enabled(view):
        if "face_slim" in row["adjust"]:
            import face_guard
            path=desk.paths[key][1]
            current=face_guard.for_step(path,face_guard.read(path),desk.paths[key][0],row["adjust"]["face_slim"])
            check(current==row["adjust"]["context"],"瘦脸定位已变化")
    return digest([ENGINE,binding,view,desk.layer_stamp(key)])


def prepare(desk,data):
    key=data["id"]
    check(key in desk.items,"照片不存在")
    check(data["action"]=="submit","invalid action")
    check(data.keys()<={"action","id","revision","mode","cell","plan","cells","binding","export_png","name"},
          "unknown run fields")
    export=data.get("export_png",False)
    check(type(export) is bool,"export_png must be boolean")
    run_name=data.get("name","运行记录")
    check(isinstance(run_name,str),"run name must be text")
    run_name=run_name.strip()
    check(0<len(run_name)<=120 and not re.search(r"[\x00-\x1f\x7f]",run_name),"invalid run name")
    payload=dict(action="build",id=key,revision=data["revision"])
    if "cells" in data:
        cells=data["cells"]
        check(isinstance(cells,list) and cells and "plan" not in data,"invalid notebook")
        _,analysis=nb.compile_cell(cells,"analysis")
        _,payload["plan"]=nb.compile_cell(cells,cells[-1]["id"])
        if "proportions" in analysis:
            payload["plan"]["proportions"]=analysis["proportions"]
    elif "plan" in data:
        payload["plan"]=data["plan"]
    book=nb.dispatch(desk,payload)
    binding=book["metadata"]["changzhao"]
    if "cells" in data or "binding" in data:
        check(binding==data.get("binding"),"工作本与工程、照片或版本不符")
    cells=nb.sources(book)
    _,base=nb.compile_cell(cells,"baseline")
    check(isinstance(base["scope"],dict) and len(base["scope"])==1,"invalid scope")
    check(isinstance(base["protect"],list) and len(base["protect"])<=16
          and all(isinstance(r,str) for r in base["protect"]),"invalid protection list")
    mode=data.get("mode","all")
    names=[c["id"] for c in cells]
    start=data.get("cell")
    check((mode=="all" and start is None) or (mode in ("cell","through","from") and start in names),
          "invalid run range")
    origin=snapshot(desk,binding)
    has_face=any(s.get("op")=="face_slim" for s in payload.get("plan",{}).get("steps",[]))
    rows=[]
    for i,name in enumerate(names):
        action,plan=nb.compile_cell(cells,name)
        if (mode=="cell" and name!=start) or (mode=="through" and i>names.index(start)):
            continue
        force=mode=="cell" or (mode=="from" and i>=names.index(start)) or action=="proportions"
        if has_face:
            force=True
        if action in ("portrait","proof"):
            # Inferred masks are not immutable saved selections.
            force=force or any("smart" in s.get("scope",{}) or beauty_warp.needs_pose(s)
                               for s in plan["steps"])
        # The final proof must materialize its own native frame for export.
        if export and action=="proof":
            force=True
        rows.append(dict(id=name,state="queued",force=force,token=digest([origin,action,plan])))
    if export:
        check(rows[-1]["id"]=="review" and action=="proof","PNG 导出需要运行人像计划的全流程对比")
    return book,dict(run=uuid.uuid4().hex,name=run_name,**binding,mode=mode,origin=origin,export_png=export,
                     created=datetime.now(timezone.utc).isoformat(timespec="seconds"),state="queued",cells=rows)


def verify_inputs(desk,status,cells):
    binding={k:status[k] for k in ("project","id","recipe","revision","runtime")}
    check(snapshot(desk,binding)==status["origin"],"文件或版本已变化，请重新载入照片")
    key=status["id"]
    flow=desk.pipeline(key)
    view=flow.view(flow.current(binding["revision"]))
    desk.exclusion(flow.job(view))
    current=next(row["id"] for row in status["cells"] if row["state"]=="running")
    _,plan=nb.compile_cell(cells,current)
    refs={layer["selection"] for layer in flow.enabled(view)}
    for item in [plan]+(plan["steps"] if "pipeline" in plan else []):
        refs.update(r for r in item.get("protect",[]) if r not in LABELS)
        if "selection" in item.get("scope",{}):
            refs.add(item["scope"]["selection"])
    for ref in refs:
        desk.selection(key,ref)


def finish(status,state,error=None):
    status["state"]=state
    if error:
        status["error"]=error
    for row in status["cells"]:
        if row["state"]=="running":
            row["state"]=state
        elif row["state"]=="queued":
            row["state"]="skipped"


class Timeline:
    def __init__(self,desk):
        self.desk=desk
        self.native=nb.portrait_pipeline.NativeCache()
        self.db=desk.store/"agent-runs.sqlite"
        self.guard=threading.Lock()
        self.pending=deque()
        self.worker=None
        self.closed=False
        recovered=[]
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("""CREATE TABLE IF NOT EXISTS runs(
                run TEXT PRIMARY KEY,photo TEXT,owner INTEGER,born REAL,live INTEGER,progress TEXT,book TEXT)""")
            con.execute("CREATE INDEX IF NOT EXISTS run_photo ON runs(photo)")
            con.execute("CREATE TABLE IF NOT EXISTS evidence(ref TEXT,token TEXT,payload BLOB,PRIMARY KEY(token,ref))")
            for pid,born,raw in con.execute("SELECT owner,born,progress FROM runs WHERE live=1").fetchall():
                try:
                    if psutil.Process(pid).create_time()==born:
                        continue
                except psutil.NoSuchProcess:
                    pass
                except psutil.AccessDenied:
                    continue
                status=json.loads(raw)
                finish(status,"interrupted","服务已退出，请重新运行")
                self._save(con,status)
                recovered.append((status["id"],status["run"]))
        for key,run in recovered:
            self._archive(key,run)

    def _archive(self,key,run):
        with self.guard:
            try:
                # During startup recovery Desk.items has not been populated yet.
                with closing(sqlite3.connect(self.db)) as con:
                    row=con.execute("SELECT progress FROM runs WHERE photo=? AND run=?",(key,run)).fetchone()
                if not row:
                    return
                status=json.loads(row[0])
                if status["state"] in LIVE:
                    return
                folder=self.desk.store/"run-notebooks"/key
                folder.mkdir(parents=True,exist_ok=True)
                check(folder.resolve()==folder.absolute(),"归档目录不可用")
                dest=folder/(run+".ipynb")
                if dest.exists():
                    return
                book=review_record(self._read_run(key,run,"notebook"),status)
                with tempfile.TemporaryDirectory(dir=folder) as scratch:
                    temp=Path(scratch)/dest.name
                    temp.write_text(json.dumps(book,ensure_ascii=False),encoding="utf-8")
                    try:
                        if os.name=="nt":
                            temp.rename(dest)
                        else:
                            os.link(temp,dest)
                    except FileExistsError:
                        return
            except Exception:
                logging.exception("Notebook archive failed for run %s",run)

    @staticmethod
    def _save(con,status):
        con.execute("UPDATE runs SET progress=?,live=? WHERE run=?",
                    (json.dumps(status),status["state"] in LIVE,status["run"]))

    def submit(self,data):
        book,status=prepare(self.desk,data)
        with self.guard:
            check(status["id"] in self.desk.items,"照片不存在")
            check(not self.closed and len(self.pending)<MAX_PENDING,"任务队列已满或正在关闭")
            with closing(sqlite3.connect(self.db)) as con, con:
                con.execute("INSERT INTO runs VALUES(?,?,?,?,1,?,?)",
                            (status["run"],status["id"],os.getpid(),psutil.Process().create_time(),
                             json.dumps(status),json.dumps(book)))
            self.pending.append((status["id"],status["run"]))
            if self.worker is None:
                self.worker=threading.Thread(target=self._drain,daemon=True,name="cv-timeline")
                self.worker.start()
        return status

    @staticmethod
    def _load(con,key,run):
        row=con.execute("SELECT progress FROM runs WHERE photo=? AND run=?",(key,run)).fetchone()
        check(row,"找不到该照片的运行记录")
        return json.loads(row[0])

    def get(self,key,run=None,part=None):
        check(key in self.desk.items,"照片不存在")
        return self._read_run(key,run,part)

    def _read_run(self,key,run,part):
        with closing(sqlite3.connect(self.db)) as con:
            if run is None:
                rows=con.execute("SELECT progress FROM runs WHERE photo=? ORDER BY rowid DESC LIMIT 50",(key,))
                return [self._brief(json.loads(row[0])) for row in rows]
            status=self._load(con,key,run)
            if not part:
                return status
            if part in ("book","notebook"):
                book=json.loads(con.execute("SELECT book FROM runs WHERE run=?",(run,)).fetchone()[0])
                if part=="notebook":
                    index={c["id"]:c for c in book["cells"]}
                    for count,row in enumerate(status["cells"],1):
                        dest=index[row["id"]]
                        dest["metadata"]["changzhao"]=row
                        if row["state"] in DONE:
                            dest.update(execution_count=count,outputs=self._outputs(con,row))
                    book["metadata"]["run"]=self._brief(status)
                return book
            row=next((r for r in status["cells"] if r["id"]==part),None)
            check(row and row["state"] in DONE,"该步骤没有可读取的结果")
            return dict(outputs=self._outputs(con,row))

    @staticmethod
    def _brief(status):
        brief={k:status[k] for k in ("id","run","revision","created","state","recipe")}
        brief["name"]=status.get("name","")
        rows=status["cells"]
        return dict(brief,total=len(rows),done=sum(r["state"] in DONE for r in rows),
                    current=next((r["id"] for r in rows if r["state"]=="running"),None))

    @staticmethod
    def _payload(con,row):
        found=con.execute("SELECT payload FROM evidence WHERE ref=? AND token=?",(row["ref"],row["token"])).fetchone()
        check(found and hashlib.sha256(found[0]).hexdigest()==row["ref"],"步骤结果不完整")
        return found[0]

    @classmethod
    def _outputs(cls,con,row):
        return json.loads(zlib.decompress(cls._payload(con,row)))

    def cancel(self,key,run):
        with closing(sqlite3.connect(self.db)) as con,con:
            con.execute("BEGIN IMMEDIATE")
            status=self._load(con,key,run)
            if status["state"]=="queued":
                finish(status,"cancelled")
            elif status["state"]=="running":
                status["state"]="stopping"
            self._save(con,status)
            return status

    def delete(self,key,run):
        check(key in self.desk.items,"照片不存在")
        check(isinstance(run,str) and re.fullmatch("[a-f0-9]{32}",run),"invalid run id")
        with self.guard:
            check(key in self.desk.items,"照片不存在")
            with closing(sqlite3.connect(self.db)) as con,con:
                con.execute("BEGIN IMMEDIATE")
                status=self._load(con,key,run)
                check(status["state"] not in LIVE,"请先停止或等待当前运行结束")
                con.execute("DELETE FROM runs WHERE photo=? AND run=?",(key,run))
                removed={(row.get("token"),row.get("ref")) for row in status["cells"]
                         if row.get("token") and row.get("ref")}
                if removed:
                    remaining=set()
                    for (raw,) in con.execute("SELECT progress FROM runs"):
                        try:
                            other=json.loads(raw)
                        except (TypeError,ValueError):
                            continue
                        for cell in other.get("cells",[]):
                            if cell.get("token") and cell.get("ref"):
                                remaining.add((cell["token"],cell["ref"]))
                    for token,ref in removed-remaining:
                        con.execute("DELETE FROM evidence WHERE token=? AND ref=?",(token,ref))
            archive=self.desk.store/"run-notebooks"/key/(run+".ipynb")
            try:
                archive.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                logging.exception("Notebook archive delete failed for run %s",run)
        return dict(run=run,deleted=True)

    def _drain(self):
        while True:
            with self.guard:
                if not self.pending:
                    self.worker=None
                    return
                key,run=self.pending.popleft()
                self.executing=key
            try:
                self._execute(key,run)
            except Exception as exc:
                message=str(exc) if isinstance(exc,ValueError) else "处理失败，请检查输入与本地存储"
                if re.search(r"[a-zA-Z]:[\\/]|\\\\",message):
                    message="处理失败，请检查本地文件"
                with closing(sqlite3.connect(self.db)) as con,con:
                    con.execute("BEGIN IMMEDIATE")
                    status=self._load(con,key,run)
                    if status["state"] in LIVE:
                        if status["state"]=="stopping":
                            finish(status,"cancelled")
                        else:
                            finish(status,"failed",message[:300])
                        self._save(con,status)
            finally:
                self._archive(key,run)
                with self.guard:
                    self.executing=None

    def _stage_export(self,stage,status,cells,session,outputs,start,ref):
        """Stage proof files and optional frozen face inputs before taking the DB lock."""
        run=status["run"]
        summary=json.loads(outputs[0]["data"]["text/plain"])
        check(summary["operation"]=="final","缺少最终检查")
        session.write_png(stage/"retouched.png",summary["metrics"])
        _,plan=nb.compile_cell(cells,"review")
        if not plan.get("limits"):
            plan.pop("limits",None)
        for filename,data in (("recipe.json",plan),("profile.json",dict(run=run,**summary))):
            (stage/filename).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        elapsed=round(time.perf_counter()-start,3)
        row=dict(status["cells"][-1],state="completed",elapsed=elapsed,ref=ref)
        completed=self.get(status["id"],run,"notebook")
        final=dict(status,state="completed",cells=status["cells"][:-1]+[row])
        completed["metadata"]["run"]=self._brief(final)
        review=completed["cells"][-1]
        review.update(outputs=outputs,execution_count=len(status["cells"]))
        review["metadata"]["changzhao"]=row
        (stage/"retouch.ipynb").write_text(json.dumps(completed,ensure_ascii=False),encoding="utf-8")
        return elapsed

    def _execute(self,key,run):
        book=self.get(key,run,"book")
        binding=book["metadata"]["changzhao"]
        cells=nb.sources(book)
        context={}
        for index in range(len(self.get(key,run)["cells"])):
            with closing(sqlite3.connect(self.db)) as con,con:
                con.execute("BEGIN IMMEDIATE")
                status=self._load(con,key,run)
                if status["state"] not in LIVE:
                    return
                if self.closed or status["state"]=="stopping":
                    finish(status,"cancelled")
                    self._save(con,status)
                    return
                row=status["cells"][index]
                status["state"]=row["state"]="running"
                self._save(con,status)
                hit=None if row["force"] else con.execute(
                    "SELECT ref FROM evidence WHERE token=? ORDER BY rowid DESC LIMIT 1",(row["token"],)).fetchone()
            with self.desk.lock, ExitStack() as cleanup:
                if self.get(key,run)["state"]=="stopping" or self.closed:
                    self._stop(key,run)
                    return
                verify_inputs(self.desk,status,cells)
                start=time.perf_counter()
                if hit:
                    ref=hit[0]
                    with closing(sqlite3.connect(self.db)) as con:
                        self._payload(con,dict(ref=ref,token=row["token"]))
                    if row["id"].startswith("step-"):
                        context["resume"]=(row["token"],ref)
                else:
                    data=dict(action="run",id=key,revision=binding["revision"],binding=binding,cells=cells,cell=row["id"])
                    result=nb.dispatch(self.desk,data,context=context)
                    payload=zlib.compress(json.dumps(result["outputs"],ensure_ascii=False).encode(),1)
                    ref=hashlib.sha256(payload).hexdigest()
                    if "portrait" in context and row["id"].startswith("step-"):
                        self.native.save((row["token"],ref),context["portrait"])
                stage=None
                elapsed=round(time.perf_counter()-start,3)
                if status.get("export_png") and row["id"]=="review":
                    tmp=cleanup.enter_context(tempfile.TemporaryDirectory(dir=self.desk.store))
                    stage=Path(tmp)/"output"
                    stage.mkdir()
                    elapsed=self._stage_export(stage,status,cells,context["portrait"],result["outputs"],start,ref)
                # All checks, including a late cancellation, precede publication.
                verify_inputs(self.desk,status,cells)
                with closing(sqlite3.connect(self.db)) as con,con:
                    if stage:
                        con.execute("ATTACH DATABASE ? AS catalog",(str(self.desk.db),))
                    con.execute("BEGIN IMMEDIATE")
                    if self._load(con,key,run)["state"]=="stopping" or self.closed:
                        finish(status,"cancelled")
                        self._save(con,status)
                        return
                    if not hit:
                        con.execute("INSERT OR IGNORE INTO evidence VALUES(?,?,?)",(ref,row["token"],payload))
                    row.update(state="cached" if hit else "completed",elapsed=elapsed,ref=ref)
                    if index==len(status["cells"])-1:
                        status["state"]="completed"
                    if stage:
                        folder=self.desk.store/"exports"
                        folder.mkdir(exist_ok=True)
                        check(folder.resolve()==folder.absolute() and not (folder/run).exists(),"导出目录不可用")
                        con.execute("INSERT INTO catalog.project_exports VALUES(?,?,?,?)",
                                    (run,key,binding["recipe"],datetime.now(timezone.utc).isoformat(timespec="seconds")))
                        stage.rename(folder/run)
                        status["png"]=self.desk.prefix+"/export/"+run+"/retouched.png"
                    self._save(con,status)

    def _stop(self,key,run):
        with closing(sqlite3.connect(self.db)) as con,con:
            con.execute("BEGIN IMMEDIATE")
            status=self._load(con,key,run)
            finish(status,"cancelled")
            self._save(con,status)

    def close(self):
        with self.guard:
            self.closed=True
            worker=self.worker
        if worker:
            worker.join()
