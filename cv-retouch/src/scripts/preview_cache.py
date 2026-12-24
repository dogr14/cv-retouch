"""Bounded workspace previews. Only reproducible derivatives may be removed."""
from contextlib import closing
import hashlib
import raw_develop as raw
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

from project_paths import CONFIG
from retouch_core import check


POLICY=json.loads((CONFIG/"cache_policy.json").read_text(encoding="utf8"))
check(set(POLICY)=={"preview_bytes","native_bytes","native_per_photo","idle_days"} and
      all(type(x) is int and x>=0 for x in POLICY.values()),"缓存配置必须为非负整数")
# Keep thumbnails for navigation, including when the preview budget is zero.
NAMES=("original.jpg","base.jpg","crop.png","raw.png","mask1.png","mask2.png")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def regular(path):
    return path.is_file() and not path.is_symlink() and path.resolve()==path.absolute() and path.stat().st_nlink==1


class PreviewCache:
    """Lifecycle operations run under the owning Desk lock or during boot."""
    def __init__(self,desk,prepare):
        self.desk=desk
        self.prepare=prepare
        self.limit=POLICY["preview_bytes"]
        self.days=POLICY["idle_days"]
        self.previous={}
        self.used={}
        with closing(sqlite3.connect(desk.db)) as con,con:
            con.execute("""CREATE TABLE IF NOT EXISTS preview_access(
                photo TEXT, version TEXT, used REAL, PRIMARY KEY(photo,version))""")
            for k,v,stamp in con.execute("SELECT photo,version,used FROM preview_access"):
                self.used[k,v]=stamp

    def folder(self,key):
        folder=self.desk.paths[key][2]
        check(re.fullmatch("[a-f0-9]{24}",key) and re.fullmatch("[a-f0-9]{16}",folder.name)
              and folder.parent==self.desk.assets/key and folder.resolve()==folder.absolute(),
              "预览路径不是受管目录")
        return folder

    def touch(self,key,folder):
        stamp=time.time()
        index=(key,folder.name)
        self.used[index]=stamp
        try:
            with closing(sqlite3.connect(self.desk.db)) as con,con:
                con.execute("INSERT OR REPLACE INTO preview_access VALUES(?,?,?)",(*index,stamp))
        except sqlite3.Error:
            logging.warning("Could not persist preview access time")

    def scan(self):
        rows=[]
        developed=set()
        for key in self.previous:
            if key not in self.desk.paths:
                continue
            media=self.desk.items[key].get("media",{})
            if media.get("develop_sha256"):
                sha,dev=media["sha256"],media["develop_sha256"]
                check(all(re.fullmatch("[0-9a-f]{64}",x) for x in (sha,dev)),"显影缓存键无效")
                path=raw.ROOT/sha/(dev+".tif")
                if path not in developed and regular(path):
                    stat=path.stat()
                    rows.append((stat.st_mtime,"raw:"+key,stat.st_size,[path]))
                    developed.add(path)
            folder=self.folder(key)
            paths=[folder/n for n in NAMES if regular(folder/n)]
            if paths:
                stats=[p.stat() for p in paths]
                stamp=self.used.get((key,folder.name),max(s.st_mtime for s in stats))
                rows.append((stamp,key,sum(s.st_size for s in stats),paths))
        return sorted(rows)

    def build(self,key,stage):
        source,recipe,_=self.desk.paths[key]
        item=self.desk.items[key]
        check(digest(source)==item["sha256"],"原片已变化")
        result=self.prepare(stage,source,self.previous[key],recipe,item["name"],key)
        check(result["sha256"]==item["sha256"] and result["id"]==key and
              self.desk.selection_recipe(key)[:16]==self.folder(key).name,"预览配方已变化")

    def remove(self,key,paths):
        if key.startswith("raw:"):
            with raw.LOCK:
                src=self.desk.paths[key[4:]][0]
                sha=digest(src)
                d=raw.recipe(src,sha)
                path=raw.ROOT/sha/(raw.digest(d)+".tif")
                check(paths==[path] and regular(path),"显影缓存位置发生变化")
                expected=raw.tiff(raw.render(raw.decode(src,d),d))
                check(hashlib.sha256(expected).hexdigest()==digest(path),"显影缓存无法重建")
                path.unlink()
            return
        # Also handles old workspaces without a trusted preview checksum table.
        # Prove byte equivalence in a temporary directory before any unlink.
        with tempfile.TemporaryDirectory(dir=self.desk.store) as tmp:
            stage=Path(tmp)
            self.build(key,stage)
            expected={p:digest(stage/p.name) for p in paths}
            check(all(regular(p) and digest(p)==sha for p,sha in expected.items()),"预览与重建结果不一致")
            for path in paths:
                path.unlink()

    def trim(self,*,clear=False):
        rows=self.scan()
        total=sum(row[2] for row in rows)
        cutoff=time.time()-self.days*86400
        skipped=[]
        # Rebuilding a preview can recreate the developed frame. Evict that frame last.
        selected=[]
        for stamp,key,size,paths in rows:
            if not clear and total<=self.limit and (not self.days or stamp>=cutoff):
                break
            selected.append((key,paths))
            total-=size
        for key,paths in sorted(selected,key=lambda row:row[0].startswith("raw:")):
            try:
                self.remove(key,paths)
            except (OSError,ValueError,KeyError,RuntimeError,TypeError) as exc:
                logging.warning("Preview retained for %s (%s)",key,type(exc).__name__)
                skipped.append(key)
        return skipped

    def maintain(self):
        try:
            self.trim()
        except (OSError,ValueError,sqlite3.Error):
            logging.warning("Preview maintenance skipped for this workspace")

    def read(self,key,name):
        folder=self.folder(key)
        path=folder/name
        check(name in NAMES and key in self.previous,"无效预览名称")
        if regular(path):
            data=path.read_bytes()
            self.touch(key,folder)
            return data
        check(not path.exists() and not path.is_symlink(),"预览路径异常")
        with tempfile.TemporaryDirectory(dir=self.desk.store) as tmp:
            stage=Path(tmp)
            self.build(key,stage)
            data=(stage/name).read_bytes()
            outputs=[stage/n for n in NAMES if (stage/n).is_file()]
            if sum(p.stat().st_size for p in outputs)<=self.limit:
                for source in outputs:
                    target=folder/source.name
                    if target.exists() or target.is_symlink():
                        continue
                    # Publish without replacing a concurrently created file.
                    try:
                        os.link(source,target)
                    except OSError:
                        # The volume may not support links. The requested bytes
                        # are already available and no existing file is replaced.
                        logging.warning("Preview not persisted for %s",key)
                        break
        self.touch(key,folder)
        self.maintain()
        return data

    def report(self,*,clear=False):
        native=self.desk.timeline.native
        before=self.scan()
        old_bytes=sum(row[2] for row in before)
        memory=native.size
        skipped=[]
        if clear:
            skipped=self.trim(clear=True)
            native.clear()
            self.desk.proxies.clear()
            self.desk.region_frame=None
        rows=self.scan() if clear else before
        size=sum(row[2] for row in rows)
        with closing(sqlite3.connect(self.desk.timeline.db)) as con:
            evidence=con.execute("SELECT coalesce(sum(length(payload)),0) FROM evidence").fetchone()[0]
        archives=0
        for key in self.desk.items:
            folder=self.desk.store/"run-notebooks"/key
            if folder.resolve()==folder.absolute():
                for p in folder.glob("*.ipynb"):
                    try:
                        if regular(p):
                            archives+=p.stat().st_size
                    except FileNotFoundError:
                        continue
        return dict(preview_bytes=size,files=sum(len(row[3]) for row in rows),
                    evidence_bytes=evidence,archive_bytes=archives,
                    preview_limit=self.limit,idle_days=self.days,native_bytes=native.size,
                    native_limit=native.limit,native_per_photo=native.per_photo,
                    checkpoints=len(native.items),removed_bytes=old_bytes-size,
                    released_native_bytes=memory-native.size,skipped=skipped)
