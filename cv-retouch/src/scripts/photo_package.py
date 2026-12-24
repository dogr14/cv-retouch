"""Portable single-photo workspace snapshots. All archive paths are generated locally."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid
import zipfile
import zlib

import local_grade
import portrait_masks
import style_m14
from retouch import metadata
from retouch_core import check

import source_io

VERSION="cvproj/2"
LIMIT=2*1024**3
MAX_RECORD=64*1024**2
MAX_ENTRIES=10000
FILES={"recipe.json","profile.json","report.json","labels.png","weight.png","face.png",
       "retouch.ipynb","retouched.png","compare.jpg","delta.png","events.jsonl",
       *(axis+".png" for axis in style_m14.AXES)}
COLUMNS={"masks":"rev,photo,bits","selections":"rev,photo,recipe,meta,weights,created",
         "edit_steps":"photo,recipe,rev,parent,label,created,payload,future",
         "corrections":"photo,run,payload"}
BLOBS={"masks":2,"selections":4}


def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def valid(value,length=64):
    check(isinstance(value,str) and re.fullmatch("[a-f0-9]{"+str(length)+"}",value),"工程编号或摘要无效")
    return value


def variant_ids(digest,fine,variant=None):
    digest=source_io.raw.variant_identity(valid(digest),variant)
    ids=[digest[:24]]
    if fine:
        ids.append(sha((digest+portrait_masks.VERSION).encode())[:24])
    return ids


def export_project(desk,key,stream):
    with desk.lock,desk.timeline.guard:
        desk.tasks.expire()
        info=desk.photos.inventory(key)
        check(not info["busy"],"请先完成当前任务再导出")
        ids=info["ids"]
        variant=desk.items[ids[0]].get("develop_variant")
        check(ids==variant_ids(info["sha256"],len(ids)>1,variant),"不兼容的精细版本")
        source=desk.paths[ids[0]][0]
        ext=source.suffix.lower()
        check(ext in source_io.EXT,"不支持的原片类型")
        files={}
        records={}
        manifest=dict(format=VERSION,name=info["name"],source="source"+ext,sha256=info["sha256"],
                      recipes=info["recipes"],files=files,records=records,runs=[])
        if variant:
            manifest["develop_variant"]=variant
        with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_STORED) as archive:
            def put(name,data):
                if name in files:
                    check(files[name]==sha(data),"资源重复且内容不同")
                    return
                limit=source_io.LIMIT if name==manifest["source"] else (
                    512*1024**2 if name.endswith("/retouched.png") else MAX_RECORD)
                check(len(files)<MAX_ENTRIES-2 and len(data)<=limit and stream.tell()+len(data)<LIMIT,
                      "单图工程包过大")
                files[name]=sha(data)
                archive.writestr(name,data)

            def copy(name,path):
                check(path.resolve()==path.absolute() and path.is_file() and path.stat().st_size<=512*1024**2,
                      "工程资源缺失、过大或包含链接")
                put(name,path.read_bytes())

            copy(manifest["source"],source)
            meta,details=metadata(source)
            put("source_meta.json",encode({**details,**meta}))
            if "develop_sha256" in meta:
                raw=source_io.raw
                d=raw.recipe(source,meta["sha256"])
                put("develop.json",raw.canonical(d))
                manifest["developed_sha256"]=hashlib.sha256(raw.frame(source,d)).hexdigest()
            check(files[manifest["source"]]==info["sha256"],"原片已改变")
            for key in ids:
                for role,folder in (("base",desk.cache.previous[key]),("detail",desk.paths[key][1].parent)):
                    for filename in sorted(FILES):
                        path=folder/filename
                        if path.is_file():
                            copy(f"{key}/{role}/{filename}",path)
            marks="("+",".join("?" for _ in ids)+")"
            with closing(sqlite3.connect(desk.db)) as con:
                for table,columns in COLUMNS.items():
                    rows=records[table]=[]
                    for raw in con.execute(f"SELECT {columns} FROM {table} WHERE photo IN {marks} ORDER BY rowid",ids):
                        row=list(raw)
                        if table in BLOBS:
                            i=BLOBS[table]
                            name=table+"/"+valid(row[0])
                            put(name,row[i])
                            row[i]=name
                        rows.append(row)
            with closing(sqlite3.connect(desk.timeline.db)) as con:
                for run,photo,progress,book in con.execute(
                        f"SELECT run,photo,progress,book FROM runs WHERE photo IN {marks} ORDER BY rowid",ids):
                    status=json.loads(progress)
                    for cell in status["cells"]:
                        if cell.get("ref"):
                            put("evidence/"+valid(cell["ref"]),desk.timeline._payload(con,cell))
                    name="books/"+valid(run,32)+".ipynb"
                    archived=desk.store/"run-notebooks"/photo/(run+".ipynb")
                    if archived.is_file():
                        copy(name,archived)
                    manifest["runs"].append([status,json.loads(book)])
            raw=encode(manifest)
            check(len(raw)<=MAX_RECORD,"工程记录过大")
            archive.writestr("project.json",raw)
            archive.writestr("project.sha256",sha(raw))
        check(stream.tell()<=LIMIT,"工程包超过 2 GiB")
        return ids[0]


class Reader:
    def __init__(self,archive):
        self.archive=archive
        entries=archive.infolist()
        names=set(archive.namelist())
        check(2<=len(entries)<=MAX_ENTRIES and len(names)==len(entries) and
              sum(e.file_size for e in entries)<=LIMIT and
              all(e.compress_type==zipfile.ZIP_STORED and not e.flag_bits&1 and
                  e.file_size==e.compress_size for e in entries),"无效工程包目录或大小")
        check(archive.getinfo("project.json").file_size<=MAX_RECORD and
              archive.getinfo("project.sha256").file_size==64,"工程索引过大")
        raw=archive.read("project.json")
        check(sha(raw).encode()==archive.read("project.sha256"),"工程索引校验失败")
        doc=self.doc=json.loads(raw)
        check(doc["format"] in ("cvproj/1",VERSION) and names==set(doc["files"])|{"project.json","project.sha256"},
              "工程包版本或目录不匹配")
        check(doc["source"] in {"source"+ext for ext in (source_io.EXT if doc["format"]==VERSION else (".jpg",".jpeg",".png"))} and
              isinstance(doc["name"],str) and 0<len(doc["name"])<=255 and doc["name"].isprintable()
              and not re.search(r"[/\\:]",doc["name"]),"照片名称无效")
        self.ids=variant_ids(doc["sha256"],len(doc["recipes"])==2,doc.get("develop_variant"))
        check(set(doc["recipes"])==set(self.ids) and set(doc["records"])==set(COLUMNS),"照片版本或记录类型无效")
        self.seen=set()

    def read(self,name,limit=MAX_RECORD):
        check(self.archive.getinfo(name).file_size<=limit,"工程资源超出大小限制")
        data=self.archive.read(name)
        check(sha(data)==self.doc["files"][name],"资源哈希不符")
        self.seen.add(name)
        return data

    def unpack(self,desk,stage):
        root=self.ids[0]
        doc=self.doc
        original=stage/"imports"/root
        original.mkdir(parents=True)
        src=original/doc["source"]
        src.write_bytes(self.read(doc["source"],source_io.LIMIT))
        if doc["format"]==VERSION:
            side=self.read("source_meta.json",1024*1024)
            if src.suffix in source_io.raw.EXT:
                (original/"develop.json").write_bytes(self.read("develop.json",8192))
            identity,details=metadata(src)
            check(json.loads(side)==json.loads(encode({**details,**identity})),"原片元数据不匹配")
            (original/"source_meta.json").write_bytes(side)
            if "develop_sha256" in identity:
                raw=source_io.raw
                d=raw.recipe(src,identity["sha256"])
                a=raw.frame(src,d,fresh=True)
                check(hashlib.sha256(a).hexdigest()==doc["developed_sha256"],"显影结果不一致，请检查解码器版本")
                del a
        meta=metadata(src)[0]
        check(meta["sha256"]==doc["sha256"] and meta["width"]*meta["height"]<=60000000,"原片校验失败")
        variant=doc.get("develop_variant")
        check(variant is None or variant==meta.get("develop_sha256"),"显影版本不匹配")
        (original/"info.json").write_bytes(encode(dict(name=doc["name"],file=src.name,develop_variant=variant)))
        for key in self.ids:
            folder=original if key==root else stage/desk.refined_dir(root).relative_to(desk.store)
            for role in ("base","detail"):
                target=folder/role
                target.mkdir(parents=True)
                for filename in FILES:
                    name=f"{key}/{role}/{filename}"
                    if name in doc["files"]:
                        (target/filename).write_bytes(self.read(name,512*1024**2 if filename=="retouched.png" else MAX_RECORD))
            recipe=folder/"detail/recipe.json"
            check(json.loads(recipe.read_bytes())["digest"]==valid(doc["recipes"][key]),"配方版本不符")
            cache=stage/"assets"/key/doc["recipes"][key][:16]
            cache.mkdir(parents=True)
            desk.cache.prepare(cache,src,folder/"base",recipe,doc["name"],key)

    def insert(self,desk,con,stage):
        doc=self.doc
        masks=set()
        selections=set()
        revisions={(r[0],r[1],r[2]) for r in doc["records"]["edit_steps"]}
        for table,cols in COLUMNS.items():
            fields=cols.split(",")
            for row in doc["records"][table]:
                check(isinstance(row,list) and len(row)==len(fields),"工程记录列数异常")
                data=dict(zip(fields,row))
                key=data["photo"]
                check(key in self.ids,"跨照片工程记录")
                if table in BLOBS:
                    index=BLOBS[table]
                    check(row[index]==table+"/"+valid(row[0]),"蒙版索引无效")
                    raw=row[index]=self.read(row[index],1024**2)
                    if table=="masks":
                        check(len(raw)==131072 and desk.mask_key(key,raw,doc["recipes"][key])==row[0],"保护蒙版校验失败")
                        masks.add((key,row[0]))
                    else:
                        meta=json.loads(data["meta"])
                        check(not meta["mask"] or (key,meta["mask"]) in masks,"选区缺少保护蒙版")
                        selections.add((key,data["recipe"],row[0]))
                        check(len(raw)==1024**2 and desk.mask_key(key,data["meta"].encode()+raw,data["recipe"])==row[0],
                              "选区校验失败")
                if table=="edit_steps":
                    steps=json.loads(data["payload"])
                    future=json.loads(data["future"])
                    check(isinstance(steps["cv"],list) and isinstance(steps["layers"],list)
                          and isinstance(future,list) and type(data["rev"]) is int
                          and 0<=data["rev"] and len(steps["layers"])<=local_grade.MAX_LAYERS,"编辑历史无效")
                    check(not steps["mask"] or (key,steps["mask"]) in masks,"编辑历史缺少保护蒙版")
                    parent=data["parent"]
                    if parent is not None:
                        check(type(parent) is int and 0<=parent<data["rev"],"撤销版本无效")
                    for ref in future+([] if parent is None else [parent]):
                        check((key,data["recipe"],ref) in revisions,"撤销或重做版本缺失")
                    for layer in steps["layers"]:
                        check((key,data["recipe"],layer["selection"]) in selections,"图层缺少关联选区")
                        local_grade.validate(layer["adjust"])
                if table=="corrections":
                    json.loads(data["payload"])
                values=",".join("?" for _ in fields)
                con.execute(f"INSERT INTO {table}({cols}) VALUES({values})",row)
        for status,book in doc["runs"]:
            key=status["id"]
            run=valid(status["run"],32)
            check(key in self.ids and status["state"] in ("completed","cancelled","interrupted","failed"),
                  "运行状态无效")
            binding=book["metadata"]["changzhao"]
            check(binding["id"]==key and binding["recipe"]==status["recipe"],"工作本归属错误")
            check((key,status["recipe"],status["revision"]) in revisions and
                  binding["revision"]==status["revision"],"工作本关联的编辑版本缺失")
            status["project"]=binding["project"]=desk.project["id"]
            for cell in status["cells"]:
                if cell["state"] in ("completed","cached"):
                    check(cell.get("ref"),"运行结果缺失")
                if cell.get("ref"):
                    ref=valid(cell["ref"])
                    payload=self.read("evidence/"+ref)
                    check(sha(payload)==ref,"工作本输出校验失败")
                    decoder=zlib.decompressobj()
                    output=decoder.decompress(payload,MAX_RECORD)
                    check(decoder.eof and isinstance(json.loads(output),list),"工作本输出无效")
                    # Imported evidence is historical, never a cache hit for a fresh plan.
                    cell["token"]=sha(("archive/"+run+"/"+ref).encode())
                    con.execute("INSERT OR IGNORE INTO timeline.evidence VALUES(?,?,?)",(ref,cell["token"],payload))
            con.execute("INSERT INTO timeline.runs VALUES(?,?,0,0,0,?,?)",
                        (run,key,encode(status).decode(),encode(book).decode()))
            name="books/"+run+".ipynb"
            if name in doc["files"]:
                folder=stage/"run-notebooks"/key
                folder.mkdir(parents=True,exist_ok=True)
                (folder/(run+".ipynb")).write_bytes(self.read(name))
        check(self.seen==set(doc["files"]),"工程包包含未登记的文件")


def destinations(desk,ids):
    root=ids[0]
    paths=[desk.assets/k for k in ids]+[desk.store/"run-notebooks"/k for k in ids]
    return [*paths,desk.refined_dir(root),desk.store/"imports"/root]


def recover(desk):
    """Pending moves from an interrupted import are isolated before normal boot."""
    with closing(sqlite3.connect(desk.db)) as con,con:
        con.execute("CREATE TABLE IF NOT EXISTS package_pending(ticket TEXT PRIMARY KEY, ids TEXT)")
        for ticket,raw in con.execute("SELECT ticket,ids FROM package_pending").fetchall():
            ids=json.loads(raw)
            check(1<=len(ids)<=2 and all(valid(k,24) for k in ids),"工程导入日志无效")
            for dest in destinations(desk,ids):
                marker=dest/(".incoming-"+valid(ticket,32))
                if marker.is_file():
                    check(dest.absolute()==dest.resolve(),"工程路径异常")
                    saved=desk.store/"package-recovery"/ticket/dest.relative_to(desk.store)
                    saved.parent.mkdir(parents=True,exist_ok=True)
                    check(not saved.exists() and saved.resolve()==saved.absolute(),"恢复目录冲突")
                    dest.rename(saved)
            con.execute("DELETE FROM package_pending WHERE ticket=?",(ticket,))


def install(desk,reader,stage):
    ids=reader.ids
    root=ids[0]
    check(root not in desk.photos.bin and not any(k in desk.items for k in ids),
          "当前工作区或回收站已有同一原片，请换一个工作区")
    targets=destinations(desk,ids)
    for dest in targets:
        check(not dest.exists() and not dest.is_symlink() and dest.resolve()==dest.absolute(),
              "目标资源已存在或路径异常，未覆盖")
    reader.unpack(desk,stage)
    ticket=uuid.uuid4().hex
    moved=[]
    with closing(sqlite3.connect(desk.db)) as con:
        con.execute("ATTACH DATABASE ? AS timeline",(str(desk.timeline.db),))
        con.execute("INSERT INTO package_pending VALUES(?,?)",(ticket,json.dumps(ids)))
        con.commit()
        try:
            con.execute("BEGIN IMMEDIATE")
            for key in ids:
                for table in (*COLUMNS,"project_exports","timeline.runs"):
                    check(not con.execute(f"SELECT 1 FROM {table} WHERE photo=? LIMIT 1",(key,)).fetchone(),
                          "目标工程已有该照片的记录")
            reader.insert(desk,con,stage)
            for dest in targets:
                src=stage/dest.relative_to(desk.store)
                if src.exists():
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    (src/(".incoming-"+ticket)).touch(exist_ok=False)
                    src.rename(dest)
                    moved.append((dest,src))
            original=targets[-1]
            source=original/reader.doc["source"]
            for key in ids:
                folder=original if key==root else desk.refined_dir(root)
                actual=desk.add(source,folder/"base",folder/"detail/recipe.json",reader.doc["name"],
                                parent=None if key==root else root,variant=reader.doc.get("develop_variant"))
                check(actual==key,"导入版本不匹配")
            con.execute("DELETE FROM package_pending WHERE ticket=?",(ticket,))
            con.commit()
        except Exception:
            con.rollback()
            for key in ids:
                desk.items.pop(key,None)
                desk.paths.pop(key,None)
                desk.cache.previous.pop(key,None)
            for dest,src in reversed(moved):
                dest.rename(src)
            with con:
                con.execute("DELETE FROM package_pending WHERE ticket=?",(ticket,))
            raise
        for dest,_ in moved:
            try:
                (dest/(".incoming-"+ticket)).unlink()
            except OSError:
                pass
    desk.cache.maintain()
    return ids[-1]


def import_project(desk,stream,size):
    check(0<size<=LIMIT,"单图工程包大小应在 2 GiB 以内")
    with tempfile.TemporaryDirectory(dir=desk.store) as tmp:
        stage=Path(tmp)
        archive=stage/"incoming.cvproj"
        with archive.open("xb") as output:
            while size:
                data=stream.read(min(size,1024**2))
                check(data,"工程包上传中断")
                size-=len(data)
                output.write(data)
        try:
            with zipfile.ZipFile(archive) as package,desk.lock,desk.timeline.guard:
                return install(desk,Reader(package),stage)
        except (zipfile.BadZipFile,zlib.error,TypeError,KeyError,IndexError,AttributeError,OverflowError,
                sqlite3.IntegrityError,RecursionError) as exc:
            raise ValueError("工程包损坏、记录冲突或缺少必要资源") from exc
