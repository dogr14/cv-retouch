"""Local single-image retouching desk. Bind only to loopback. No external resources."""
import argparse
import agent_links
import source_io
import export_image
import delivery_proof
import proof_session
import develop
import base64
import errno
import hashlib
from io import BytesIO
from functools import lru_cache
from contextlib import closing
from http.client import HTTPConnection
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit, unquote, quote
import uuid
import webbrowser

from PIL import Image
from retouch import check, load, metadata, write_json
from studio import read
import style_m13 as m13
import style_m14 as m14
import local_grade
import portrait_search
import portrait_masks
import smart_regions
import agent_tasks
import edit_pipeline
import layer_preview
import color_agent
import agent_notebook
import agent_timeline
import workspaces
import photo_projects
import photo_package
import portrait_desk
import preview_cache
from pearl_detail import AXES, validate, np
from project_paths import ROOT, SRC, PROCESSED

WEB = SRC/"web"/"review"
STORE = PROCESSED/"review-local"
FILES = {"original.jpg","base.jpg","thumb.jpg","crop.png","raw.png","mask1.png","mask2.png"}
MAX_FILE = source_io.LIMIT
BASE=m14.base.DEFAULT
LABELS=dict(depth="明暗塑形",blush="腮红",under_eye="卧蚕珠光",shimmer="脸颊闪粉",lip_gloss="唇部光泽",
            smooth="磨皮",rose="冷玫瑰调",sculpt="立体塑形",pearl="珠光",body="身体强度")
REGISTRY=dict(version="m1.7",quick="/api/quick",
    tasks=dict(version="m1.7.3.1",path="/api/local/tasks",controls=local_grade.RANGES),
    segmentation=dict(version=portrait_masks.VERSION,path="/api/refine"),
    regions=dict(version="m1.7.2",path="/api/regions",parts=smart_regions.PARTS,max_points=16),
    search=dict(path="/api/search",radius=[1,40],axes=portrait_search.CONTROLS,
                styles=[k for k,path in portrait_search.STYLES.items() if path.is_file()]),
    local=dict(ranges=local_grade.RANGES,max_layers=local_grade.MAX_LAYERS,
    grid=[1024,1024],format="uint8 row-major base64",list="/api/selections/{id}",
    preview="/api/local/preview",tool_preview="/api/tool-preview",export="/api/local/export"),controls=[
    dict(key=k,label=label,group="base" if k in BASE else "detail",min=0,max=100,step=1)
    for k,label in LABELS.items()])


def settings(item,p):
    check(isinstance(p,dict),"参数应为对象")
    detail={k:v for k,v in p.items() if k not in BASE}
    validate(detail)
    base={k:p[k] for k in BASE if k in p}
    if not base:
        base=item.get("base",BASE)
    m14.base.validate(base)
    if not item["detail"]:
        check(detail==item["params"],"此图已保护面部细节")
    return {**base,**detail}


@lru_cache(maxsize=1)
def local_base(src,path,stamp,values,protection):
    """One immutable native frame across all desks. Export bypasses this cache."""
    params=dict(values)
    excluded=None if protection is None else np.frombuffer(protection,np.bool_).reshape(1024,1024)
    rec,maps=m14.frozen(path,metadata(src)[0],m14.VERSION)
    frame,effect=m14.base.render(load(src,False),m14.protect_maps(maps,excluded),
                                rec["landmarks"],rec["mode"],{k:params[k] for k in BASE})
    del effect
    if rec["layers"]:
        l,t,r,b=rec["crop"]
        layers=m14.restore(path,rec,rec["crop"])
        m14.protect_details(layers,excluded,rec["crop"],frame.shape[1],frame.shape[0])
        face=frame[t:b,l:r,:3]
        face[:]=m14.mix(face,layers,{k:params[k] for k in AXES})
    frame.setflags(write=False)
    maps[1].setflags(write=False)
    return frame,maps[1]


def proxy(frame,path,limit):
    im=Image.fromarray(frame)
    im.thumbnail((limit,limit),Image.Resampling.LANCZOS)
    if im.mode=="RGBA":
        canvas=Image.new("RGB",im.size,(105,106,110))
        canvas.paste(im,mask=im.getchannel("A"))
        im=canvas
    im.save(path,format="JPEG",quality=94,subsampling=0)


def prepare(folder,source,previous,recipe,name,key):
    src=metadata(source)[0]
    rec,_=m14.frozen(recipe,src,m14.VERSION)
    old=read(previous/"recipe.json")
    check(old["source"]==src and old["maps"]==rec["maps"] and
          old["profile"]["parameters"]==rec["base"],"M1.3 基础版本不匹配")
    box=rec["crop"]
    for path,label in ((source,"original"),(previous/"retouched.png","base")):
        frame=load(path,False)
        proxy(frame,folder/(label+".jpg"),2100)
        if box:
            l,t,r,b=box
            im=Image.fromarray(frame[t:b,l:r])
            im.save(folder/("raw.png" if label=="original" else "crop.png"),compress_level=1)
        if label=="original":
            if box:
                x,y=(l+r)//2,(t+b)//2
                radius=round(max(r-l,b-t)*.81)
                thumb=frame[max(0,y-radius):y+radius,max(0,x-radius):x+radius]
            else:
                thumb=frame
            proxy(thumb,folder/"thumb.jpg",300)
            del thumb
        del frame
    if rec["layers"]:
        m=m14.restore(recipe,rec,box)
        for i,a in enumerate((m[:,:,:3],m[:,:,2:])):
            Image.fromarray(a).save(folder/f"mask{i+1}.png",compress_level=1)
    item=dict(id=key,name=name,box=box,detail=bool(rec["layers"]),mode=rec["mode"],
              params=rec["profile"]["parameters"],**src)
    write_json(folder/"item.json",item)
    return item


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def preference(history):
    """One latest non-revoked win per source. Never infer a win from a preview."""
    latest={}
    for event in history:
        latest[event["sha256"]]=event
    selected=[e for e in latest.values() if e["choice"] in ("A","B")]
    ranges={}
    for k in LABELS:
        vals=[e[e["choice"]][k] for e in selected if k in e["A"] and k in e["B"] and e["A"][k]!=e["B"][k]]
        if len(vals)>=3:
            low,high=np.percentile(vals,[25,75])
            ranges[k]=[max(0,int(low)-12),min(100,int(np.ceil(high))+12)]
        else:
            ranges[k]=[0,100]
    return dict(samples=len(selected),ranges=ranges)


class Desk:
    def __init__(self,store=STORE,*,project=workspaces.DEFAULT,name=workspaces.DEFAULT_NAME):
        self.project=dict(id=project,name=name)
        self.prefix=workspaces.prefix(project)
        self.store=store
        self.assets=store/"assets"
        self.assets.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock()
        self.drafts=develop.Drafts(self)
        self.proofs=proof_session.Proofs(self)
        self.quick_lock=threading.Lock()
        self.proxies={}
        self.tool_window=None
        self.region_frame=None
        self.items={}
        self.paths={}
        self.db=store/"reviews.sqlite"
        self.tasks=agent_tasks.Tasks(self,proxy)
        self.colors=color_agent.ColorAgent(self,proxy)
        self.timeline=agent_timeline.Timeline(self)
        with closing(sqlite3.connect(self.db)) as con:
            workspaces.initialize(con)
            edit_pipeline.initialize(con)
            con.execute("CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS masks(rev TEXT PRIMARY KEY, photo TEXT, bits BLOB)")
            con.execute("""CREATE TABLE IF NOT EXISTS selections(
                rev TEXT PRIMARY KEY,photo TEXT,recipe TEXT,meta TEXT,weights BLOB,created TEXT)""")
            con.execute("CREATE INDEX IF NOT EXISTS selection_photo ON selections(photo,recipe)")
            con.execute("CREATE TABLE IF NOT EXISTS corrections(id INTEGER PRIMARY KEY, photo TEXT, run TEXT, payload TEXT)")
            con.execute("""CREATE TABLE IF NOT EXISTS project_exports(
                run TEXT PRIMARY KEY, photo TEXT, recipe TEXT, created TEXT)""")
            con.commit()

        photo_package.recover(self)
        self.photos=photo_projects.Projects(self)
        self.portraits=portrait_desk.Portraits(self)
        self.cache=preview_cache.PreviewCache(self,prepare)

    def add(self,src,prev,recipe,name,*,parent=None,variant=None):
        identity=metadata(src)[0]
        sha=identity["sha256"]
        if "develop_sha256" in identity:
            check(read(recipe)["source"]==identity,"显影配方与基础版本不匹配，请检查显影边车和解码器版本")
        if variant is not None:
            check(variant==identity.get("develop_sha256"),"原片与显影版本不匹配")
        scoped=source_io.raw.variant_identity(sha,variant)
        key=scoped[:24]
        if parent:
            check(parent==key,"原片已变化")
            key=hashlib.sha256((scoped+portrait_masks.VERSION).encode()).hexdigest()[:24]
        if key in self.items:
            return key
        folder=self.assets/key
        version=read(recipe)["digest"][:16]
        folder=folder/version
        if not folder.exists():
            folder.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.store) as tmp:
                stage=Path(tmp)/"cache"
                stage.mkdir()
                prepare(stage,src,prev,recipe,name,key)
                stage.rename(folder)
        item=read(folder/"item.json")
        side=src.with_name("source_meta.json")
        if side.is_file():
            item["media"]=read(side)
        if variant is not None:
            item["develop_variant"]=variant
        item["base"]=read(recipe)["base"]
        report=prev/"report.json"
        item["fine"]=report.is_file() and read(report).get("inference",{}).get("segmentation")==portrait_masks.VERSION
        if parent:
            item["parent"]=parent
        self.paths[key]=(src,recipe,folder)
        self.items[key]=item
        self.cache.previous[key]=prev
        return key

    def boot(self,*,restore=None):
        def wanted(src,root=None):
            if not restore and not self.photos.bin:
                return True
            sha=metadata(src)[0]["sha256"]
            return sha==restore["sha256"] if restore else (root or sha[:24]) not in self.photos.bin
        for n in (() if self.prefix else ("2692","2709","2718")):
            src=ROOT/f"local/inputs/DSC_{n}.png"
            prev=ROOT/"local/processed"/"m13-study-02"/n
            recipe=ROOT/"local/processed"/"m14-study-02"/n/"recipe.json"
            if src.exists() and recipe.exists() and (prev/"retouched.png").exists() and wanted(src):
                self.add(src,prev,recipe,src.name)
        for info in sorted((self.store/"imports").glob("*/info.json")):
            d=info.parent
            if (restore and d.name!=restore["id"]) or (not restore and d.name in self.photos.bin):
                continue
            meta=read(info)
            if wanted(d/meta["file"],d.name):
                self.add(d/meta["file"],d/"base",d/"detail/recipe.json",meta["name"],variant=meta.get("develop_variant"))
        for key in list(self.items):
            if restore and (key!=restore["id"] or len(restore["ids"])==1):
                continue
            if not self.items[key].get("parent") and self.refined_dir(key).is_dir():
                self.refine(key)
        if not restore:
            self.cache.maintain()

    def refined_dir(self,key):
        return self.store/"refined"/portrait_masks.VERSION/key

    def refine(self,key):
        item=self.items[key]
        if item["fine"]:
            return key
        src=self.paths[key][0]
        dest=self.refined_dir(key)
        if not dest.exists():
            check(metadata(src)[0]["sha256"]==item["sha256"],"原片已变化")
            with tempfile.TemporaryDirectory(dir=self.store) as tmp:
                folder=Path(tmp)/"session"
                folder.mkdir()
                self.process(src,folder)
                dest.parent.mkdir(parents=True,exist_ok=True)
                folder.rename(dest)
        name=Path(item["name"])
        return self.add(src,dest/"base",dest/"detail/recipe.json",name.stem+"-精细"+name.suffix,parent=key,
                        variant=item.get("develop_variant"))

    def process(self,src,folder,*,neutral=False):
        opts=SimpleNamespace(command="apply",input=src,out=folder/"base",gpu="RTX 2060",
                             profile=None,edits=None,full=True,_handoff={})
        if neutral:
            opts.edits=folder/"neutral-base.json"
            write_json(opts.edits,dict.fromkeys(BASE,0))
        base=m13.main(opts)
        check(base["full_written"],"基础版本未通过肤色或剪切检查")
        profile=ROOT/"local/processed/m14-study-02/2692/profile.json"
        opts.out=folder/"detail"
        opts.profile=profile if not neutral and not self.prefix and profile.exists() else None
        if neutral:
            opts.edits=None
            opts.profile=folder/"neutral-detail.json"
            write_json(opts.profile,dict(engine=m14.VERSION,base=dict.fromkeys(BASE,0),
                                         parameters=dict.fromkeys(AXES,0)))
        opts.full=False
        opts.adapt=not neutral
        opts.base=folder/"base/recipe.json"
        result=m14.main(opts)
        check(not result["guards_failed"],"细节参数未通过检查")

    def import_file(self,stream,size,name,*,neutral=False):
        check(0<size<=MAX_FILE,"单张照片上限为 256 MiB")
        ext=Path(name).suffix.lower()
        check(ext in source_io.EXT,"该文件格式不支持")
        if neutral:
            check(ext in (".jpg",".jpeg",".png"),"人像试修导入支持 JPEG 和 PNG")
        with tempfile.TemporaryDirectory(dir=self.store) as tmp:
            folder=Path(tmp)/"session"
            folder.mkdir()
            src=folder/("source"+ext)
            with src.open("xb") as f:
                remaining=size
                while remaining:
                    block=stream.read(min(1024*1024,remaining))
                    check(block,"上传中断")
                    f.write(block)
                    remaining-=len(block)
            if ext in source_io.raw.EXT:
                sha=source_io.sha(src)
                check(sha[:24] not in self.photos.bin,"这张照片已在回收站")
                check(sha[:24] not in self.items,"该 RAW 已存在，不会覆盖原显影")
                return self.drafts.start(src,name,sha)
            return self.publish_import(src,name,neutral=neutral)

    def publish_import(self,src,name,*,new_version=False,neutral=False):
        folder=src.parent
        meta,info=metadata(src)
        variant=meta["develop_sha256"] if new_version else None
        key=source_io.raw.variant_identity(meta["sha256"],variant)[:24]
        if variant:
            check(not any(item.get("develop_sha256")==variant for item in self.items.values()),"该显影版本已存在")
            stem=re.sub(r"-RAW-[0-9a-f]{8}$","",Path(name).stem)
            name=stem[:225]+"-RAW-"+variant[:8]+src.suffix
        check(key not in self.photos.bin,"这张照片已在回收站，请先恢复")
        if key in self.items:
            check("develop_sha256" not in meta,"该 RAW 已存在")
            return key
        write_json(folder/"source_meta.json",{**info,**meta})
        if neutral:
            self.process(src,folder,neutral=True)
        else:
            self.process(src,folder)
        dest=self.store/"imports"/key
        dest.parent.mkdir(exist_ok=True)
        write_json(folder/"info.json",dict(name=name,file=src.name,develop_variant=variant))
        folder.rename(dest)
        try:
            return self.add(dest/src.name,dest/"base",dest/"detail/recipe.json",name,variant=variant)
        except Exception:
            dest.rename(folder)
            raise

    def registry(self):
        registry=dict(REGISTRY,io=export_image.registry())
        registry["io"]["proof"]=dict(displays=delivery_proof.DISPLAYS,long_edge=delivery_proof.LONG_EDGE,
                                     retain_seconds=proof_session.TTL)
        if not self.prefix:
            return registry
        def scope(v):
            if isinstance(v,dict):
                return {k:scope(x) for k,x in v.items()}
            return self.prefix+v if isinstance(v,str) and v.startswith("/api/") else v
        return scope(registry)

    def presets(self):
        with closing(sqlite3.connect(self.db)) as con:
            rows=con.execute("SELECT id,name,params,created FROM style_presets ORDER BY rowid DESC")
            return [dict(id=i,name=n,params=json.loads(p),created=t) for i,n,p,t in rows]

    def save_preset(self,data):
        name=workspaces.label(data.get("name"))
        params=data.get("params")
        check(isinstance(params,dict) and set(params)==set(LABELS) and
              all(type(x) is int and 0<=x<=100 for x in params.values()),"请提供完整的十项整数参数")
        values=settings(self.items[data["id"]],params)
        key=uuid.uuid4().hex
        with closing(sqlite3.connect(self.db)) as con:
            try:
                con.execute("INSERT INTO style_presets VALUES(?,?,?,?,?)",
                            (key,name,name.casefold(),json.dumps(values),now()))
                con.commit()
            except sqlite3.IntegrityError:
                raise ValueError("预设名已存在，请换一个名称") from None
        return dict(id=key,name=name)

    def state(self):
        with closing(sqlite3.connect(self.db)) as con:
            events=[json.loads(row[0]) for row in con.execute("SELECT payload FROM events ORDER BY id")]
        hidden={k for e in self.photos.bin.values() for k in e["ids"]}
        return dict(items=list(self.items.values()),events=[e for e in events if e.get("id") not in hidden],
                    preference=preference(events),registry=self.registry(),project=self.project,trash=self.photos.listing())

    def mask_key(self,key,bits,recipe=None):
        digest=recipe or self.selection_recipe(key)
        return hashlib.sha256(key.encode()+digest.encode()+bits).hexdigest()

    def save_mask(self,data):
        key=data["id"]
        bits=base64.b64decode(data["bits"],validate=True)
        check(len(bits)==1024*128,"保护层尺寸错误")
        if not any(bits):
            return dict(mask="")
        rev=self.mask_key(key,bits)
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT OR IGNORE INTO masks VALUES(?,?,?)",(rev,key,bits))
            con.commit()
        return dict(mask=rev)

    def exclusion(self,data):
        rev=data.get("mask","")
        if rev=="":
            return None
        key=data["id"]
        check(isinstance(rev,str) and re.fullmatch("[a-f0-9]{64}",rev),"保护层编号错误")
        with closing(sqlite3.connect(self.db)) as con:
            row=con.execute("SELECT bits FROM masks WHERE rev=? AND photo=?",(rev,key)).fetchone()
        check(row and self.mask_key(key,row[0])==rev,"保护层与照片或配方不匹配")
        return np.unpackbits(np.frombuffer(row[0],np.uint8)).reshape(1024,1024).astype(bool)

    def selection_recipe(self,key):
        return read(self.paths[key][1])["digest"]

    def project_files(self,key):
        """The editor's catalog is the project boundary. No host directory enumeration."""
        check(key in self.paths,"照片不存在")
        recipe=self.selection_recipe(key)
        with closing(sqlite3.connect(self.db)) as con:
            exports=[dict(run=run,created=created,files=export_image.files(self.store/"exports"/run)) for run,created in con.execute(
                "SELECT run,created FROM project_exports WHERE photo=? AND recipe=? ORDER BY rowid DESC",
                (key,recipe))]
            masks=[rev for rev,bits in con.execute(
                "SELECT rev,bits FROM masks WHERE photo=? ORDER BY rowid DESC",(key,))
                if self.mask_key(key,bits,recipe)==rev]
        selections=[{k:s[k] for k in ("selection","name","created")} for s in self.selections(key)]
        groups=["base","detail"] if self.items[key]["detail"] else ["base"]
        scripts=[dict(op=g,keys=[c["key"] for c in REGISTRY["controls"] if c["group"]==g]) for g in groups]
        return dict(id=key,scripts=scripts,masks=masks,selections=selections,exports=exports,
                    beauty_templates=agent_notebook.BEAUTY_TEMPLATES,
                    notebook=self.paths[key][1].with_name("retouch.ipynb").is_file())

    def published(self,run):
        with closing(sqlite3.connect(self.db)) as con:
            row=con.execute("SELECT photo,recipe FROM project_exports WHERE run=?",(run,)).fetchone()
        if not row:
            return False
        if row[0] in self.paths:
            return self.selection_recipe(row[0])==row[1]
        return any(e["recipes"].get(row[0])==row[1] for e in self.photos.bin.values())

    def landmark_frame(self,key):
        src,path,_=self.paths[key]
        stamp=(key,*(p.stat().st_mtime_ns for p in
                     (src,path,path.with_name("labels.png"),path.with_name("weight.png"))))
        if self.region_frame is None or self.region_frame[0]!=stamp:
            self.region_frame=(stamp,smart_regions.Frame(src,path))
        return self.region_frame[1]

    def region(self,data):
        smart_regions.validate(data)
        key=data["id"]
        excluded=self.exclusion(data)
        weights,info=self.landmark_frame(key).propose(data,excluded)
        return dict(weights=base64.b64encode(weights.tobytes()).decode("ascii"),info=info)

    def selections(self,key):
        with closing(sqlite3.connect(self.db)) as con:
            rows=con.execute("SELECT rev,meta,created FROM selections WHERE photo=? AND recipe=? ORDER BY rowid DESC",
                             (key,self.selection_recipe(key)))
            return [dict(json.loads(meta),selection=rev,created=created) for rev,meta,created in rows]

    def selection_record(self,data):
        key=data["id"]
        name=data["name"]
        check(isinstance(name,str) and 0<len(name.strip())<=48 and name.isprintable(),"请填写 1–48 字的选区名称")
        raw=base64.b64decode(data["weights"],validate=True)
        check(len(raw)==1024**2 and any(raw),"选区为空或尺寸错误")
        excluded=self.exclusion(data)
        if excluded is not None:
            check(np.frombuffer(raw,np.uint8).reshape(1024,1024)[~excluded].any(),"选区全部受到保护")
        params=settings(self.items[key],data["params"])
        meta=json.dumps(dict(name=name.strip(),mask=data.get("mask",""),params=params),sort_keys=True)
        recipe=self.selection_recipe(key)
        rev=self.mask_key(key,meta.encode()+raw,recipe)
        return rev,key,recipe,meta,raw,now()

    def save_selection(self,data):
        record=self.selection_record(data)
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT OR IGNORE INTO selections VALUES(?,?,?,?,?,?)",record)
            con.commit()
        return dict(selection=record[0])

    def selection(self,key,rev):
        check(isinstance(rev,str) and re.fullmatch("[0-9a-f]{64}",rev),"选区编号错误")
        with closing(sqlite3.connect(self.db)) as con:
            row=con.execute("SELECT meta,weights FROM selections WHERE photo=? AND recipe=? AND rev=?",
                            (key,self.selection_recipe(key),rev)).fetchone()
        check(row and self.mask_key(key,row[0].encode()+row[1])==rev,"选区与照片或配方不匹配")
        return json.loads(row[0]),np.frombuffer(row[1],np.uint8).reshape(1024,1024).copy()

    def pipeline(self,key):
        return edit_pipeline.Pipeline(self,key)

    def process_steps(self,data):
        key=data["id"]
        action=data.get("action")
        if action=="discard_proof":
            check(data.keys()=={"id","action","proof_token"},"无效的打样清理请求")
            return self.proofs.discard(key,data["proof_token"])
        flow=self.pipeline(key)
        if action=="open":
            existing=flow.read()
            if existing:
                return flow.view(existing)
            params=settings(self.items[key],data["params"])
            return flow.start(params,data.get("mask",""),data.get("legacy",[]),BASE)
        if action=="profile":
            params=data.get("params")
            check(isinstance(params,dict) and set(params)==set(LABELS),"全局配方需要十项参数")
            return flow.profile(data,settings(self.items[key],params))
        if action in ("compose","export","proof"):
            return flow.render(data,proxy)
        return flow.mutate(data)

    def local_job(self,data,*,baseline=None):
        stack="layers" in data
        check(set(data)==({"id","layers"} if stack else {"id","selection","adjust"}),"局部请求字段错误")
        key=data["id"]
        rows=data["layers"] if stack else [dict(selection=data["selection"],adjust=data["adjust"])]
        check(isinstance(rows,list) and 1<=len(rows)<=local_grade.MAX_LAYERS,"请选择 1–8 个图层")
        local=[]
        for row in rows:
            check(isinstance(row,dict) and set(row)=={"selection","adjust"},"图层需要 selection 和 adjust")
            local_grade.validate(row["adjust"])
            meta,grid=self.selection(key,row["selection"])
            if "face_slim" in row["adjust"]:
                import face_guard
                check(not any("face_slim" in info["adjust"] for _,info in local),"自然瘦脸仅支持单层")
                src,path,_=self.paths[key]
                rec,(labels,_)=m14.frozen(path,metadata(src)[0],m14.VERSION)
                current=face_guard.for_step(path,rec,src,row["adjust"]["face_slim"])
                check(current==row["adjust"]["context"],"瘦脸定位或模型已变化")
                grid=face_guard.face_grid(labels,grid,"boundary" in row["adjust"]["face_slim"])
            if not local:
                job=baseline or dict(id=key,params=meta["params"],mask=meta["mask"])
                excluded=self.exclusion(job)
            check(baseline is not None or (job["params"]==meta["params"] and job["mask"]==meta["mask"]),
                  "图层基准不同，请在同一组参数和保护层下重新保存选区")
            if excluded is not None:
                grid[excluded]=0
            local.append((grid,dict(name=meta["name"],mask=job["mask"],**row)))
        return job,local if stack else local[0],excluded

    def local_run(self,data,export=False):
        spec=data.get("spec") if export else None
        job,local,excluded=self.local_job({k:v for k,v in data.items() if k!="spec"} if export else data)
        if spec is not None:
            job["spec"]=spec
        if export:
            return self.export(job,local)
        frame,skin=self.local_frame(job,excluded)
        return self.local_preview(frame,skin,local)

    def local_frame(self,job,excluded):
        key=job["id"]
        src,path,_=self.paths[key]
        params=settings(self.items[key],job["params"])
        frame,skin=local_base(src,path,self.layer_stamp(key),tuple(sorted(params.items())),
                              None if excluded is None else excluded.tobytes())
        return frame.copy(),skin.copy()

    def layer_stamp(self,key):
        src,path,_=self.paths[key]
        names=["labels","weight"]
        if self.items[key]["detail"]:
            names.extend(AXES)
        files=[src,path,*(path.with_name(n+".png") for n in names)]
        return tuple((s.st_mtime_ns,s.st_size,s.st_ino) for s in (f.stat() for f in files))

    def local_preview(self,frame,skin,local):
        # Keep small retouch areas readable instead of shrinking a whole portrait.
        h,w=frame.shape[:2]
        ys,xs=np.nonzero(np.maximum.reduce([g for g,_ in local_grade.entries(local)]))
        left,top=int(xs.min())*w//1024,int(ys.min())*h//1024
        right,bottom=((int(xs.max())+1)*w+1023)//1024,((int(ys.max())+1)*h+1023)//1024
        pad=max(96,max(right-left,bottom-top)//5)
        box=[max(0,left-pad),max(0,top-pad),min(w,right+pad),min(h,bottom+pad)]
        l,t,r,b=box
        def jpeg():
            buf=BytesIO()
            proxy(frame[t:b,l:r],buf,1800)
            return base64.b64encode(buf.getvalue()).decode("ascii")
        before=jpeg()
        result=local_grade.render(frame,local,skin)
        return dict(before=before,after=jpeg(),box=box,**result)

    def vote(self,data):
        item=self.items[data["id"]]
        check(item["detail"],"保护模式不参与偏好统计")
        choice=data["choice"]
        check(choice in ("A","B","undo"),"无效选择")
        a,b=(settings(item,data[k]) for k in ("A","B"))
        check(choice=="undo" or a!=b,"两个版本参数相同")
        self.exclusion(data)
        event=dict(id=item["id"],sha256=item["sha256"],name=item["name"],choice=choice,mask=data.get("mask",""),
                   A=a,B=b,time=now(),engine=m14.VERSION)
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT INTO events(payload) VALUES(?)",(json.dumps(event),))
            con.commit()
        return self.state()

    def search(self,data):
        check(data.keys()<={"id","style","params","radius","mask"},"未知搜索字段")
        key=data["id"]
        src,recipe,_=self.paths[key]
        item=self.items[key]
        initial=settings(item,data.get("params",{**item["base"],**item["params"]}))
        folder=self.store/"search"/uuid.uuid4().hex
        result=portrait_search.run(folder,src,recipe,initial,data.get("mask",""),self.exclusion(data),
                                   data.get("style","common"),data.get("radius",20))
        return dict(result,folder="参数搜索 / "+folder.name)

    def save_correction(self,data):
        key,run=data["id"],data["run"]
        check(isinstance(run,str) and re.fullmatch("[0-9a-f]{32}",run),"搜索记录编号无效")
        path=self.store/"search"/run/"report.json"
        check(path.is_file(),"找不到该次搜索记录，请重新搜索")
        report=read(path)
        check(report["source"]["sha256"]==self.items[key]["sha256"]
              and report["recipe_digest"]==self.selection_recipe(key)
              and report["mask"]==data.get("mask",""),"照片、配方或保护层已变化，请重新搜索")
        final=settings(self.items[key],data["params"])
        suggested=report["params"]
        record=dict(id=key,run=run,style=report["style"],style_digest=report["style_digest"],
                    suggested=suggested,final=final,time=now(),mask=report["mask"],
                    delta={k:final[k]-suggested[k] for k in final})
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("BEGIN IMMEDIATE")
            last=con.execute("SELECT payload FROM corrections WHERE run=? ORDER BY id DESC LIMIT 1",(run,)).fetchone()
            if not last or json.loads(last[0])["final"]!=final:
                con.execute("INSERT INTO corrections(photo,run,payload) VALUES(?,?,?)",
                            (key,run,json.dumps(record)))
            con.commit()
        return record

    def quick(self,data):
        key=data["id"]
        src,path,_=self.paths[key]
        if "base" in data:
            m14.base.validate(data["base"])
        stamp=(key,src.stat().st_mtime_ns,path.stat().st_mtime_ns,
               *(path.with_name(n).stat().st_mtime_ns for n in ("labels.png","weight.png")))
        if stamp not in self.proxies:
            rec,maps=m14.frozen(path,metadata(src)[0],m14.VERSION)
            frame=load(src,False)
            h,w=frame.shape[:2]
            if max(w,h)>1152:
                import cv2
                scale=1152/max(w,h)
                frame=cv2.resize(frame,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
            if len(self.proxies)>=3:
                self.proxies.pop(next(iter(self.proxies)))
            self.proxies[stamp]=(rec,maps,frame)
        rec,maps,frame=self.proxies[stamp]
        if "base" not in data:
            return {"ready":True}
        maps=m14.protect_maps(maps,self.exclusion(data))
        result,_=m14.base.render(frame,maps,rec["landmarks"],rec["mode"],data["base"])
        buf=BytesIO()
        proxy(result,buf,1152)
        response=dict(full=base64.b64encode(buf.getvalue()).decode("ascii"))
        if rec["crop"]:
            h,w=frame.shape[:2]
            l,t,r,b=rec["crop"]
            sx,sy=w/rec["source"]["width"],h/rec["source"]["height"]
            # Encode the signed adjustment only, retaining native texture in the browser.
            roi=np.s_[round(t*sy):max(round(t*sy)+1,round(b*sy)),round(l*sx):max(round(l*sx)+1,round(r*sx))]
            delta=result[roi][:,:,:3].astype(np.int16)-frame[roi][:,:,:3]
            buf=BytesIO()
            Image.fromarray((delta+128).clip(0,255).astype(np.uint8)).save(buf,format="PNG",compress_level=1)
            response["delta"]=base64.b64encode(buf.getvalue()).decode("ascii")
        return response

    def preview(self,data):
        src,path,_=self.paths[data["id"]]
        p=data["base"]
        m14.base.validate(p)
        rec,maps=m14.frozen(path,metadata(src)[0],m14.VERSION)
        excluded=self.exclusion(data)
        maps=m14.protect_maps(maps,excluded)
        result,_effect=m14.base.render(load(src,False),maps,rec["landmarks"],rec["mode"],p)
        buf=BytesIO()
        proxy(result,buf,2100)
        response=dict(full=base64.b64encode(buf.getvalue()).decode("ascii"))
        if rec["crop"]:
            l,t,r,b=rec["crop"]
            buf=BytesIO()
            Image.fromarray(result[t:b,l:r]).save(buf,format="PNG",compress_level=1)
            response["crop"]=base64.b64encode(buf.getvalue()).decode("ascii")
        return response

    def export(self,data,local=None,*,proof=None,retain=None):
        check("proof_token" not in data,"复用打样请通过当前处理版本导出")
        src,recipe,_=self.paths[data["id"]]
        params=settings(self.items[data["id"]],data["params"])
        spec=export_image.validate(data["spec"]) if "spec" in data else None
        check(proof is None or spec is not None,"缺少打样成片规格")
        with tempfile.TemporaryDirectory(dir=self.store) as tmp:
            patch=Path(tmp)/"edits.json"
            write_json(patch,{k:params[k] for k in AXES})
            result=m14.main(SimpleNamespace(command="retune",input=src,recipe=recipe,edits=patch,
                                            base_edits={k:params[k] for k in BASE},excluded=self.exclusion(data),
                                            out=Path(tmp)/"result",adapt=False,full=True,local=local,
                                            high_precision=bool(spec and spec["bit_depth"]>8),
                                            working_profile=spec["color"].get("working_profile") if spec else None))
            check(result["full_written"],"未通过导出检查，请降低腮红或明暗强度。"+", ".join(result["guards_failed"]))
            stage=Path(tmp)/"result"
            manifest=export_image.publish(stage,src,spec) if spec else None
            if proof is not None:
                summary=delivery_proof.inspect(stage,manifest,**proof)
                if retain is not None:
                    summary.update(self.proofs.hold(retain,spec,stage,manifest))
                return summary
            return self.finish_export(data["id"],stage,manifest)

    def finish_export(self,photo,stage,manifest,*,portrait_version=None):
        """The only publication path for both fresh renders and verified proofs."""
        key=uuid.uuid4().hex
        dest=self.store/"exports"/key
        dest.parent.mkdir(exist_ok=True)
        check(dest.parent.resolve()==dest.parent.absolute() and not dest.exists(),"工程导出目录异常")
        stage.rename(dest)
        try:
            with closing(sqlite3.connect(self.db)) as con:
                con.execute("INSERT INTO project_exports VALUES(?,?,?,?)",
                            (key,photo,self.selection_recipe(photo),now()))
                if portrait_version is not None:
                    con.execute("INSERT INTO portrait_deliveries VALUES(?,?)",(key,portrait_version))
                con.commit()
        except Exception:
            dest.rename(stage)
            raise
        prefix=f"{self.prefix}/export/{key}/"
        result=dict(url=prefix+"retouched.png",profile=prefix+"profile.json",run=key,folder="工程导出 / "+key[:8])
        if manifest:
            result.update(spec=manifest["spec"],warnings=manifest["warnings"],gamut=manifest.get("gamut"),
                          outputs=[dict(name=n,url=prefix+quote(n),path=str((dest/n).resolve()))
                                   for n in export_image.files(dest)])
        return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def headers_for(self,typ,size,status=200,download=None):
        self.send_response(status)
        self.send_header("Content-Type",typ)
        self.send_header("Content-Length",str(size))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'")
        if download:
            self.send_header("Content-Disposition","attachment; filename*=UTF-8''"+quote(download,safe=""))
        self.end_headers()

    def reply(self,data,status=200):
        payload=json.dumps(data,ensure_ascii=False).encode()
        self.headers_for("application/json; charset=utf-8",len(payload),status)
        self.wfile.write(payload)

    def serve(self,path,download=None):
        if not path.is_file() or path.resolve()!=path.absolute():
            return self.reply(dict(error="不存在"),404)
        typ={".svg":"image/svg+xml",".png":"image/png",".jpg":"image/jpeg",".js":"text/javascript; charset=utf-8",
             ".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".json":"application/json",
             ".ipynb":"application/octet-stream"}
        with path.open("rb") as f:
            self.headers_for({**typ,**export_image.MIME}[path.suffix.lower()],path.stat().st_size,download=download)
            shutil.copyfileobj(f,self.wfile)

    def allowed(self,post=False):
        hosts={f"{name}:{self.server.server_port}" for name in ("127.0.0.1","localhost")}
        host=self.headers.get("Host")
        return (host in hosts and self.headers.get("Origin","http://"+host)=="http://"+host
                and (not post or self.headers.get("X-Desk")=="1"))

    def route_desk(self):
        path=urlsplit(self.path).path
        if not path.startswith("/p/"):
            return self.server.desk
        match=re.fullmatch(r"/p/([a-f0-9]{32})(/.*)",path)
        if match:
            try:
                self.path=match[2]
                return self.server.open_project(match[1])
            except (OSError,ValueError,KeyError,RuntimeError,sqlite3.Error):
                pass
        self.reply(dict(error="工程不存在或暂不可用"),404)
        return None

    def do_GET(self):
        if not self.allowed():
            return self.reply({},403)
        desk=self.route_desk()
        if desk is None:
            return
        path=urlsplit(self.path).path
        if path=="/api/projects":
            return self.reply(workspaces.listing(self.server.desk.db))
        run=re.fullmatch(r"/api/runs/([a-f0-9]{24})(?:/([a-f0-9]{32})(?:/([a-z0-9-]+))?)?",path)
        if run:
            try:
                return self.reply(desk.timeline.get(*run.groups()))
            except (ValueError,sqlite3.Error):
                return self.reply(dict(error="未找到运行记录或结果"),404)
        if path=="/api/presets":
            return self.reply(desk.presets())
        if path=="/api/state":
            return self.reply(desk.state())
        portrait=re.fullmatch(r"/api/portrait/([a-f0-9]{24})/([0-9]{1,9})/([a-z]+)\.png",path)
        if portrait:
            try:
                with desk.lock:
                    file=desk.portraits.image(portrait[1],int(portrait[2]),portrait[3])
                return self.serve(file)
            except (OSError,KeyError,ValueError,sqlite3.Error):
                return self.reply(dict(error="未找到有效的试修图像"),404)
        package=re.fullmatch(r"/api/package/([a-f0-9]{24})",path)
        if package:
            if self.headers.get("X-Desk")!="1":
                return self.reply({},403)
            with tempfile.TemporaryFile(dir=desk.store) as output:
                try:
                    root=photo_package.export_project(desk,package[1],output)
                except (ValueError,OSError,KeyError,sqlite3.Error):
                    return self.reply(dict(error="工程导出失败，请检查原片、运行状态或文件完整性"),400)
                self.headers_for("application/octet-stream",output.tell(),download=root+".cvproj")
                output.seek(0)
                shutil.copyfileobj(output,self.wfile)
            return
        if path=="/api/cache":
            with desk.lock:
                result=desk.cache.report()
            return self.reply(result)
        if path=="/api/photos":
            with desk.lock:
                catalog=desk.photos.catalog()
            return self.reply(catalog)
        if path=="/api/registry":
            return self.reply(desk.registry())
        project=re.fullmatch(r"/api/project/([a-f0-9]{24})(/notebook)?",path)
        if project and project[1] in desk.paths:
            try:
                if project[2]:
                    return self.serve(desk.paths[project[1]][1].with_name("retouch.ipynb"),"retouch.ipynb")
                return self.reply(desk.project_files(project[1]))
            except (OSError,KeyError,ValueError):
                return self.reply(dict(error="工程资源暂不可用"),404)
        timeline=re.fullmatch(r"/api/pipeline/([a-f0-9]{24})(/history)?",path)
        if timeline and timeline[1] in desk.paths:
            flow=desk.pipeline(timeline[1])
            if timeline[2]:
                return self.reply(flow.history())
            state=flow.read()
            return self.reply(flow.view(state) if state else {})
        if path=="/api/local/tasks/active":
            with desk.lock:
                result=desk.tasks.dispatch(None,"active",{})
            return self.reply(result)
        match=re.fullmatch(r"/api/corrections/([a-f0-9]{24})",path)
        if match and match[1] in desk.items:
            with closing(sqlite3.connect(desk.db)) as con:
                rows=con.execute("SELECT payload FROM corrections WHERE photo=? ORDER BY id DESC LIMIT 50",(match[1],))
                return self.reply([json.loads(row[0]) for row in rows])
        selection=re.fullmatch(r"/api/selections/([a-f0-9]{24})(?:/([a-f0-9]{64}))?",path)
        if selection and selection[1] in desk.paths:
            key,rev=selection.groups()
            if not rev:
                return self.reply(desk.selections(key))
            try:
                meta,grid=desk.selection(key,rev)
                return self.reply(dict(meta,weights=base64.b64encode(grid).decode("ascii")))
            except ValueError as exc:
                return self.reply(dict(error=str(exc)),400)
        if path=="/api/agent-links":
            if self.headers.get("X-Desk")!="1":
                return self.reply({},403)
            return self.reply(agent_links.status())
        if path in ("/agent-links.js","/agent-links.css","/jaw-editor.js","/portrait.js","/portrait.css") or re.fullmatch(r"/[a-z0-9-]+-color\.svg",path):
            return self.serve(WEB/path[1:])
        if path in ("/","/desk.js","/desk.css","/masks.js","/explorer.js","/explorer.css","/documents.js","/documents.css"):
            return self.serve(WEB/(path[1:] or "index.html"))
        if path=="/api/notebook/example":
            return self.serve(agent_notebook.DEFAULT_PLAN)
        if path=="/api/notebook/portrait":
            return self.serve(agent_notebook.PORTRAIT_PLAN)
        mask=re.fullmatch(r"/mask/([a-f0-9]{24})/([a-f0-9]{64}|labels|weight)",path)
        if mask and mask[1] in desk.paths:
            key,kind=mask.groups()
            if kind in ("labels","weight"):
                return self.serve(desk.paths[key][1].parent/(kind+".png"))
            try:
                grid=desk.exclusion(dict(id=key,mask=kind))
            except ValueError as exc:
                return self.reply(dict(error=str(exc)),400)
            return self.reply(dict(bits=base64.b64encode(np.packbits(grid)).decode("ascii")))
        match=re.fullmatch(r"/image/([a-f0-9]{24})/([a-z0-9.]+)",path)
        if match and match[1] in desk.paths and match[2] in FILES:
            key,name=match.groups()
            if name=="thumb.jpg":
                return self.serve(desk.paths[key][2]/name)
            try:
                with desk.lock:
                    data=desk.cache.read(key,name)
            except (OSError,KeyError,ValueError,RuntimeError,sqlite3.Error):
                return self.reply(dict(error="无法读取或重建预览"),404)
            self.headers_for("image/png" if name.endswith(".png") else "image/jpeg",len(data))
            self.wfile.write(data)
            return
        match=re.fullmatch(r"/export/([a-f0-9]{32})/([^/]+)",unquote(path))
        if match and desk.published(match[1]):
            folder=desk.store/"exports"/match[1]
            if match[2] in export_image.files(folder):
                return self.serve(folder/match[2],match[2])
        self.reply({},404)

    def do_POST(self):
        if not self.allowed(True):
            # Windows may reset a socket closed with an unread POST body.
            # Reject immediately, then discard one bounded chunk without parsing.
            self.close_connection=True
            self.reply({},403)
            try:
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(.1)
                self.rfile.read1(8192)
            except OSError:
                pass
            return
        desk=self.route_desk()
        if desk is None:
            return
        try:
            n=int(self.headers["Content-Length"])
            if self.path=="/api/package":
                key=photo_package.import_project(desk,self.rfile,n)
                return self.reply(dict(id=key,state=desk.state()))
            if self.path in ("/api/import","/api/portrait/import"):
                name=unquote(self.headers.get("X-Name",""))
                check(0<len(name)<=255 and not re.search(r"[/\\\x00-\x1f]",name),"文件名无效")
                with desk.lock:
                    if self.path=="/api/portrait/import":
                        key=desk.import_file(self.rfile,n,name,neutral=True)
                    else:
                        key=desk.import_file(self.rfile,n,name)
                    if isinstance(key,dict):
                        return self.reply(key)
                    desk.cache.maintain()
                return self.reply(dict(id=key,state=desk.state()))
            check(0<n<={"/api/mask":180000,"/api/selections":1410000,"/api/color":196608,
                        "/api/tool-preview":1410000,"/api/notebook":196608,"/api/runs":196608}.get(self.path,8192),"无效请求")
            data=json.loads(self.rfile.read(n))
            if self.path=="/api/portrait":
                with desk.lock:
                    response=desk.portraits.dispatch(data)
                return self.reply(response)
            action=re.fullmatch(r"/api/develop/(reopen|preview|commit|cancel)",self.path)
            if action:
                with desk.lock:
                    result=desk.drafts.run(action[1],data)
                    if action[1]=="commit":
                        desk.cache.maintain()
                return self.reply(result)
            if self.path=="/api/projects":
                if isinstance(data,dict) and set(data)=={"name"}:
                    return self.reply(workspaces.create(self.server.desk.db,data["name"]))
                if isinstance(data,dict) and set(data)=={"action","id"} and data["action"]=="delete":
                    return self.reply(self.server.delete_project(data["id"]))
                check(False,"仅支持工程显示名或删除工程")
            if self.path=="/api/cache":
                check(data=={"action":"clear"},"只支持清理当前工作区的可重建缓存")
                with desk.lock:
                    result=desk.cache.report(clear=True)
                return self.reply(result)
            if self.path=="/api/photos":
                check(isinstance(data,dict) and data.keys()<={"action","id","token","removed"},"无效工程操作")
                return self.reply(desk.photos.change(data))
            route=re.fullmatch(r"/api/local/tasks(?:/([a-f0-9]{32})/(poll|preview|resolve))?",self.path)
            if route:
                check(isinstance(data,dict),"无效任务数据")
                with desk.lock:
                    result=desk.tasks.dispatch(route[1],route[2] or "create",data)
                return self.reply(result)
            check(isinstance(data,dict) and data.get("id") in desk.items,"照片不存在")
            if self.path=="/api/agent-jaw":
                import agent_jaw
                return self.reply(agent_jaw.request(desk,data))
            if self.path=="/api/agent-masks":
                import agent_api
                return self.reply(agent_api.mask_request(desk,data))
            if self.path=="/api/agent-skin/commit":
                import agent_commit
                return self.reply(agent_commit.commit(desk,data))
            if self.path=="/api/runs":
                if data["action"]=="cancel":
                    return self.reply(desk.timeline.cancel(data["id"],data["run"]))
                if data["action"]=="delete":
                    return self.reply(desk.timeline.delete(data["id"],data["run"]))
                check(data["action"]=="submit","无效任务")
                return self.reply(desk.timeline.submit(data))
            if self.path=="/api/notebook":
                with desk.lock:
                    result=agent_notebook.dispatch(desk,data)
                return self.reply(result)
            if self.path=="/api/color":
                with desk.lock:
                    result=desk.colors.dispatch(data)
                return self.reply(result)
            if self.path=="/api/tool-preview":
                with desk.lock:
                    result=layer_preview.preview(desk,data,proxy)
                return self.reply(result)
            if self.path=="/api/pipeline":
                with desk.lock:
                    result=desk.process_steps(data)
                return self.reply(result)
            if self.path=="/api/presets":
                return self.reply(desk.save_preset(data))
            if self.path=="/api/regions":
                with desk.lock:
                    result=desk.region(data)
                return self.reply(result)
            if self.path=="/api/refine":
                with desk.lock:
                    key=desk.refine(data["id"])
                    desk.cache.maintain()
                return self.reply(dict(id=key,item=desk.items[key]))
            if self.path=="/api/search":
                with desk.lock:
                    result=desk.search(data)
                return self.reply(result)
            if self.path=="/api/corrections":
                with desk.lock:
                    check(data["id"] in desk.items,"照片不存在")
                    result=desk.save_correction(data)
                return self.reply(result)
            if self.path=="/api/selections":
                with desk.lock:
                    check(data["id"] in desk.items,"照片不存在")
                    result=desk.save_selection(data)
                return self.reply(result)
            if self.path in ("/api/local/preview","/api/local/export"):
                with desk.lock:
                    result=desk.local_run(data,self.path.endswith("/export"))
                return self.reply(result)
            if self.path=="/api/mask":
                with desk.lock:
                    check(data["id"] in desk.items,"照片不存在")
                    result=desk.save_mask(data)
                return self.reply(result)
            if self.path=="/api/vote":
                with desk.lock:
                    check(data["id"] in desk.items,"照片不存在")
                    result=desk.vote(data)
                return self.reply(result)
            if self.path=="/api/quick":
                with desk.quick_lock:
                    result=desk.quick(data)
                return self.reply(result)
            if self.path=="/api/preview":
                with desk.lock:
                    result=desk.preview(data)
                return self.reply(result)
            if self.path=="/api/export":
                with desk.lock:
                    result=desk.export(data)
                return self.reply(result)
            self.reply({},404)
        except ConnectionError:
            return  # Browser closed while a preview was being rendered.
        except (OSError,sqlite3.Error):
            self.reply(dict(error="本地文件或数据库暂不可用"),400)
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:
            msg=str(exc)
            if re.search(r"[a-zA-Z]:[\\/]|\\\\|/(?:home|mnt|tmp)/",msg):
                msg="本地处理失败，请检查输入和模型配置"
            self.reply(dict(error=msg),400)
        except Exception as exc:
            self.reply(dict(error="处理失败 "+type(exc).__name__),500)


def self_check(port):
    # Test the actual loopback socket without inheriting browser proxy settings.
    with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as conn:
        conn.request("GET","/")
        response=conn.getresponse()
        check(response.status==200 and b"desk.js" in response.read(),"Review page unavailable")
        conn.request("GET","/api/state")
        response=conn.getresponse()
        check(response.status==200,"Review API unavailable")
        return len(json.loads(response.read())["items"])


class LocalServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can admit a second listener on the exact same port.
    allow_reuse_address=False

    def open_project(self,key):
        with self.project_lock:
            if key not in self.projects:
                name,store=workspaces.lookup(self.desk.db,key)
                scoped=Desk(store,project=key,name=name)
                scoped.boot()
                self.projects[key]=scoped
            return self.projects[key]

    def delete_project(self,key):
        workspaces.prefix(key)
        if key==workspaces.DEFAULT:
            raise ValueError("默认工程不能删除")
        with self.project_lock:
            scoped=self.projects.get(key)
            if scoped is not None:
                with scoped.lock,scoped.quick_lock:
                    if scoped.portraits.running:
                        raise ValueError("请等待人像试修完成")
                    scoped.tasks.expire()
                    with closing(sqlite3.connect(scoped.timeline.db)) as con:
                        live=con.execute("SELECT coalesce(sum(live),0) FROM runs").fetchone()[0]
                    with scoped.timeline.guard:
                        if (live or scoped.tasks.live or scoped.timeline.pending
                                or getattr(scoped.timeline,"executing",None) is not None):
                            raise ValueError("请先结束 Agent 交接或等待运行完成")
                        scoped.timeline.closed=True
                        scoped.portraits.closed=True
                        worker=scoped.timeline.worker
                    if worker:
                        worker.join()
                    scoped.proofs.close()
                    for task in list(scoped.tasks.live):
                        scoped.tasks.close(task)
            try:
                return workspaces.delete(self.desk.db,key)
            finally:
                self.projects.pop(key,None)

    def desks(self):
        with self.project_lock:
            return [self.desk,*self.projects.values()]

    def server_close(self):
        super().server_close()
        if hasattr(self,"desk"):
            for current in self.desks():
                with current.lock:
                    current.proofs.close()

    def server_bind(self):
        self.project_lock=threading.Lock()
        self.projects={}
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()


def bind_server(port,auto):
    try:
        return LocalServer(("127.0.0.1",port),Handler)
    except OSError as exc:
        if not auto or not port or exc.errno not in (errno.EADDRINUSE,errno.EACCES,10048,10013):
            raise
        print(f"Port {port} unavailable. Choosing a free local port.",flush=True)
        return LocalServer(("127.0.0.1",0),Handler)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--open",action="store_true")
    p.add_argument("--auto-port",action="store_true")
    p.add_argument("--diagnose",action="store_true")
    p.add_argument("--prepare",action="store_true")
    args=p.parse_args()
    print("Preparing local photo previews, please wait...",flush=True)
    desk=Desk()
    desk.boot()
    if args.prepare:
        print(len(desk.items),"ready")
        return
    with bind_server(args.port,args.auto_port) as srv:
        srv.desk=desk
        url=f"http://127.0.0.1:{srv.server_port}/"
        worker=threading.Thread(target=srv.serve_forever,daemon=True)
        worker.start()
        try:
            count=self_check(srv.server_port)
            if args.diagnose:
                print(f"PASS  {url}  ({count} photos). Diagnostic server stopping.")
                return
            print(f"READY  {url}  ({count} photos)\nKeep this window open. Ctrl+C to stop.",flush=True)
            if args.open:
                threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
            while worker.is_alive():
                worker.join(2)
                for current in srv.desks():
                    if current.tasks.live and current.lock.acquire(blocking=False):
                        try:
                            current.tasks.expire()
                        finally:
                            current.lock.release()
        except KeyboardInterrupt:
            print("Stopped.")
        finally:
            srv.shutdown()
            for current in srv.desks():
                current.timeline.close()
                with current.lock:
                    for task in list(current.tasks.live):
                        current.tasks.close(task)


if __name__=="__main__":
    main()
