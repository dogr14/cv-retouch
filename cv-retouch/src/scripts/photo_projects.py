"""Workspace-local photo inventory and reversible trash. No permanent deletion."""
from contextlib import closing
from datetime import datetime,timezone
import hashlib
import json
import re
import sqlite3

from retouch_core import check
from raw_develop import variant_identity


def checked_id(value):
    check(isinstance(value,str) and re.fullmatch("[a-f0-9]{24}",value),"照片编号无效")
    return value


def files(folder):
    """Measure logical file bytes. Never follow symlinks or Windows junctions."""
    check(folder.resolve()==folder.absolute(),"资源目录包含链接，请检查工程")
    if not folder.exists():
        return dict(files=0,bytes=0)
    count=size=0
    stack=[folder]
    while stack:
        path=stack.pop()
        check(not path.is_symlink() and not getattr(path,"is_junction",lambda:False)(),"工程中存在链接，停止操作")
        if path.is_dir():
            stack.extend(path.iterdir())
        else:
            count+=1
            size+=path.stat().st_size
    return dict(files=count,bytes=size)


def summarize(groups):
    return {field:sum(g[field] for g in groups) for field in ("files","bytes")}


def recycle_folder(path):
    import sys
    check(sys.platform=="win32","仅支持 Windows 回收站")
    import pythoncom
    from win32com.shell import shell,shellcon
    from win32com.server.exception import COMException

    from win32com.server.policy import DesignatedWrapPolicy

    class Guard(DesignatedWrapPolicy):
        def __init__(self):
            self._wrap_(self)

        _com_interfaces_=[shell.IID_IFileOperationProgressSink]
        _public_methods_=["PreDeleteItem","PostDeleteItem"]

        def PreDeleteItem(self,flags,item):
            if not flags & 0x80:  # TSF_DELETE_RECYCLE_IF_POSSIBLE
                raise COMException(desc="拒绝永久删除",scode=-2147467260)

        def PostDeleteItem(self,*args):
            pass

    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        op=pythoncom.CoCreateInstance(shell.CLSID_FileOperation,None,
            pythoncom.CLSCTX_INPROC_SERVER,shell.IID_IFileOperation)
        # FOFX_RECYCLEONDELETE. Never retry with a filesystem delete.
        op.SetOperationFlags(0x80000 | shellcon.FOF_ALLOWUNDO | shellcon.FOF_NOERRORUI |
                             shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT)
        item=shell.SHCreateItemFromParsingName(str(path),None,shell.IID_IShellItem)
        op.DeleteItem(item,pythoncom.WrapObject(Guard(),shell.IID_IFileOperationProgressSink))
        op.PerformOperations()
        check(not op.GetAnyOperationsAborted() and not path.exists(),"未能移入 Windows 回收站")
    finally:
        pythoncom.CoUninitialize()


class Projects:
    def __init__(self,desk):
        self.desk=desk
        self.bin={}
        with closing(sqlite3.connect(desk.db)) as con,con:
            con.execute("""CREATE TABLE IF NOT EXISTS photo_bin(
                root TEXT PRIMARY KEY, phase TEXT NOT NULL, manifest TEXT NOT NULL)""")
            records=con.execute("SELECT root,phase,manifest FROM photo_bin").fetchall()
        for root,phase,raw in records:
            entry=json.loads(raw)
            check(root==entry["id"] and phase in ("moving","trashed","restoring","recycled"),"回收站记录异常")
            if phase=="recycled":
                entry["recycled"]=True
            elif phase!="trashed":
                # Roll back interrupted moves before boot can regenerate caches.
                self.move(entry,phase=="restoring")
                self.record(entry,"trashed" if phase=="restoring" else None)
            if phase!="moving":
                self.bin[root]=entry

    def record(self,entry,phase):
        with closing(sqlite3.connect(self.desk.db)) as con,con:
            if phase is None:
                con.execute("DELETE FROM photo_bin WHERE root=?",(entry["id"],))
            elif phase=="moving":
                con.execute("INSERT INTO photo_bin VALUES(?,?,?)",
                            (entry["id"],phase,json.dumps(entry,ensure_ascii=False)))
            else:
                con.execute("UPDATE photo_bin SET phase=? WHERE root=?",(phase,entry["id"]))

    def listing(self):
        return [dict(id=e["id"],name=e["name"],removed=e["removed"],managed=e["managed"])
                for e in sorted(self.bin.values(),key=lambda e:e["removed"],reverse=True)
                if not e.get("recycled") or (self.desk.store/"photo-trash"/checked_id(e["id"])).is_dir()]

    def catalog(self):
        groups={}
        for k,v in self.desk.items.items():
            root=v.get("parent",k)
            row=groups.setdefault(root,dict(id=root,name=self.desk.items[root]["name"],ids=[]))
            row["ids"].append(k)
        return dict(project=self.desk.project,photos=list(groups.values()),trash=self.listing())

    def inventory(self,key):
        desk=self.desk
        check(checked_id(key) in desk.items,"照片不存在")
        root=checked_id(desk.items[key].get("parent",key))
        ids=[root]+sorted(checked_id(k) for k,v in desk.items.items() if v.get("parent")==root)
        source=desk.paths[root][0]
        sha=desk.items[root]["sha256"]
        variant=desk.items[root].get("develop_variant")
        check(variant_identity(sha,variant)[:24]==root and all(desk.items[k]["sha256"]==sha and
              desk.items[k].get("develop_variant")==variant for k in ids),"原片与版本不匹配")
        recipes={k:desk.selection_recipe(k) for k in ids}
        owned={}
        for kind in ("assets","run-notebooks"):
            for k in ids:
                directory=desk.store/kind/k
                if directory.exists() or directory.is_symlink():
                    check(directory.is_dir(),"工程资源目录无效")
                    owned[kind+"/"+k]=files(directory)
        refs=set()
        for k in ids:
            recipe=desk.paths[k][1]
            refs.add(recipe.parent)
            if recipe.parent.name=="detail":
                refs.add(recipe.parent.parent/"base")
        history=summarize([files(p) for p in refs])
        previews=summarize([g for k,g in owned.items() if k.startswith("assets/")])
        books=summarize([g for k,g in owned.items() if k.startswith("run-notebooks/")])
        marks="("+",".join("?" for _ in ids)+")"
        with closing(sqlite3.connect(desk.db)) as con:
            records={table:con.execute(f"SELECT count(*) FROM {table} WHERE photo IN {marks}",ids).fetchone()[0]
                     for table in ("edit_steps","masks","selections","corrections")}
            exports=[r for r, in con.execute(f"SELECT run FROM project_exports WHERE photo IN {marks}",ids)]
        check(all(re.fullmatch("[a-f0-9]{32}",run) for run in exports),"导出编号异常")
        published=summarize([files(desk.store/"exports"/run) for run in exports])
        with closing(sqlite3.connect(desk.timeline.db)) as con:
            runs,live=con.execute(f"SELECT count(*),coalesce(sum(live),0) FROM runs WHERE photo IN {marks}",ids).fetchone()
        latest=[desk.pipeline(k).read() for k in ids]
        layers=sum(len(row["steps"].get("layers",[])) for row in latest if row)
        records.update(runs=runs,exports=len(exports),layers=layers)
        busy=bool(live or any(k in desk.portraits.running for k in ids)
                  or getattr(desk.timeline,"executing",None) in ids or
                  any(t.key in ids for t in desk.tasks.live.values()))
        result=dict(id=root,name=desk.items[root]["name"],sha256=sha,ids=ids,recipes=recipes,
                    original_bytes=source.stat().st_size,
                    sidecar_bytes=sum(p.stat().st_size for p in (source.with_name("source_meta.json"),source.with_name("develop.json")) if p.is_file()),managed=summarize(owned.values()),resources=owned,
                    history=history,published=published,previews=previews,notebooks=books,records=records,busy=busy)
        result["token"]=hashlib.sha256(json.dumps([desk.project["id"],result],sort_keys=True).encode()).hexdigest()
        return result

    def move(self,entry,into_bin,*,preflight=False):
        store=self.desk.store
        root=checked_id(entry["id"])
        pairs=[]
        for relative in entry["resources"]:
            check(re.fullmatch(r"(assets|run-notebooks)/[a-f0-9]{24}",relative)
                  and relative.split("/")[1] in entry["ids"],"回收站资源路径无效")
            live=store/relative
            archived=store/"photo-trash"/root/relative
            src,dest=(live,archived) if into_bin else (archived,live)
            for path in (src,dest):
                check(path.resolve()==path.absolute() and not path.is_symlink(),"回收站目录包含链接")
            check(src.exists()!=dest.exists(),"资源缺失或目标已存在，停止移动")
            if preflight:
                check(src.is_dir() and not dest.exists(),"资源缺失或目标已存在，停止移动")
                check(files(src)==entry["resources"][relative],"资源已变化，停止移动")
            if src.exists():
                pairs.append((src,dest))
        if preflight:
            return
        for src,dest in pairs:
            dest.parent.mkdir(parents=True,exist_ok=True)
            src.rename(dest)

    def change(self,data):
        desk=self.desk
        action=data.get("action")
        key=checked_id(data.get("id"))
        check(action in ("inspect","trash","restore","recycle"),"无效工程操作")
        with desk.lock,desk.quick_lock,desk.timeline.guard:
            desk.tasks.expire()
            if action in ("restore","recycle"):
                check(key in self.bin,"回收站中没有该照片")
                entry=self.bin[key]
                check(not any(k in desk.items for k in entry["ids"]),"已有同名工程，请刷新")
                self.move(entry,False,preflight=True)
                if action=="recycle":
                    check(data.get("removed")==entry["removed"],"请刷新回收站后重试")
                    folder=desk.store/"photo-trash"/key
                    check(folder.is_dir() and entry["resources"] and files(folder)==entry["managed"],
                          "归档目录为空或有变化，停止移动")
                    for group in folder.iterdir():
                        check(group.name in ("assets","run-notebooks") and group.is_dir()
                              and all(group.name+"/"+p.name in entry["resources"] for p in group.iterdir()),
                              "存在未登记的资源")
                    # Keep boot exclusions. A Windows restore makes the entry visible again.
                    self.record(entry,"recycled")
                    entry["recycled"]=True
                    recycle_folder(folder)
                    return dict(ids=entry["ids"],state=desk.state())
                self.record(entry,"restoring")
                try:
                    self.move(entry,False)
                    desk.boot(restore=entry)
                    check(all(k in desk.items and desk.selection_recipe(k)==v for k,v in entry["recipes"].items()),
                          "原片或历史配方已变化，无法恢复")
                    self.record(entry,None)
                except Exception:
                    self.hide(entry)
                    self.move(entry,True)
                    self.record(entry,"trashed")
                    raise
                del self.bin[key]
            else:
                entry=self.inventory(key)
                if action=="inspect":
                    return entry
                check(not entry["busy"],"请先结束 Agent 交接或等待运行完成")
                check(entry["token"]==data.get("token"),"工程内容已变化，请重新查看详情")
                entry["removed"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
                self.move(entry,True,preflight=True)
                self.record(entry,"moving")
                try:
                    self.move(entry,True)
                    self.record(entry,"trashed")
                except Exception:
                    self.move(entry,False)
                    self.record(entry,None)
                    raise
                self.bin[entry["id"]]=entry
                self.hide(entry)
            return dict(ids=entry["ids"],state=desk.state())

    def hide(self,entry):
        desk=self.desk
        ids=entry["ids"]
        desk.timeline.native.clear(entry["id"])
        for key in ids:
            desk.proofs.close(key)
            desk.cache.previous.pop(key,None)
            desk.items.pop(key,None)
            desk.paths.pop(key,None)
        for stamp in list(desk.proxies):
            if stamp[0] in ids:
                del desk.proxies[stamp]
        for uid,draft in list(desk.colors.drafts.items()):
            if draft["scope"][0] in ids:
                del desk.colors.drafts[uid]
        desk.region_frame=None
