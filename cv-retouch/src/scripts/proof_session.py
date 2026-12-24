"""Single-use verified delivery held by one Desk, always under its lock."""
from copy import deepcopy
from dataclasses import dataclass
import json
import logging
import math
from pathlib import Path
import re
import tempfile
import threading
import time
import uuid

import export_image
import local_grade
import preview_cache
import source_io
import style_m14 as m14
from retouch_core import check

TTL=600
EXPIRED="打样已失效或被替换，请重新预览成片"


def validate_token(token):
    check(type(token)==str and re.fullmatch("[0-9a-f]{32}",token),"无效的打样编号")


def binding(view,spec):
    # Freeze the values, including the enabled layers, selection IDs and protection.
    return json.dumps([view,spec],sort_keys=True,allow_nan=False,separators=(",",":"))


def files(stage,known=None):
    check(stage.is_dir() and stage.resolve()==stage.absolute(),"打样目录已改变")
    hashes={}
    for path in stage.iterdir():
        check(preview_cache.regular(path),"打样包含异常文件")
        # publish() just hashed the large master and delivery. On reuse, hash
        # every file afresh, including non-downloadable masks and reports.
        hashes[path.name]=(known or {}).get(path.name) or preview_cache.digest(path)
    return hashes


@dataclass
class Pending:
    token: str
    photo: str
    snapshot: str
    temp: tempfile.TemporaryDirectory
    manifest: dict
    hashes: dict
    deadline: float
    timer: threading.Timer

    @property
    def stage(self):
        return Path(self.temp.name)/"result"

    @property
    def delivery_sha256(self):
        return self.hashes[self.manifest["spec"]["filename"]]

    def summary(self):
        return dict(proof_token=self.token,expires_in=max(0,math.ceil(self.deadline-time.monotonic())),
                    delivery_sha256=self.delivery_sha256)


class Proofs:
    def __init__(self,desk):
        self.desk=desk
        self.pending=None

    def close(self,photo=None):
        entry=self.pending
        if entry is not None and (photo is None or entry.photo==photo):
            self.pending=None
            entry.timer.cancel()
            try:
                entry.temp.cleanup()
            except OSError:
                # Publication or a new edit may already be committed. A sharing
                # violation on the obsolete scratch folder cannot roll it back.
                logging.warning("打样已失效，临时目录仍被占用 %s",entry.temp.name)

    def discard(self,photo,token):
        validate_token(token)
        entry=self.pending
        match=entry is not None and entry.photo==photo and entry.token==token
        if match:
            self.close()
        return dict(discarded=match)

    def expire(self,photo,token):
        with self.desk.lock:
            self.discard(photo,token)

    def hold(self,view,spec,stage,manifest):
        hashes=files(stage,manifest["sha256"])
        check(manifest["sha256"].items()<=hashes.items() and "export.json" in hashes,"打样文件不完整")
        token=uuid.uuid4().hex
        timer=threading.Timer(TTL,self.expire,args=(view["id"],token))
        timer.daemon=True
        temp=tempfile.TemporaryDirectory(dir=self.desk.store,prefix=".proof-")
        try:
            entry=Pending(token,view["id"],binding(view,spec),temp,deepcopy(manifest),hashes,
                          time.monotonic()+TTL,timer)
            stage.rename(entry.stage)
            self.close()
            self.pending=entry
            timer.start()
            return entry.summary()
        except Exception:
            if self.pending and self.pending.token==token:
                self.pending=None
            timer.cancel()
            temp.cleanup()
            raise

    def require(self,view,spec,token):
        validate_token(token)
        entry=self.pending
        check(entry and entry.token==token and entry.photo==view["id"],EXPIRED)
        if time.monotonic()>=entry.deadline:
            self.close()
            raise ValueError(EXPIRED)
        check(entry.snapshot==binding(view,spec),"处理版本或导出规格已变化，请重新预览成片")
        try:
            src,recipe,_=self.desk.paths[view["id"]]
            # Read the original again, including the current RAW sidecar. Check
            # the recipe signature and every frozen input used by retune.
            rec,_=m14.frozen(recipe,source_io.metadata(src)[0],m14.VERSION)
            if rec["layers"]:
                m14.restore(recipe,rec,rec["crop"])
            if rec.get("local"):
                local_grade.restore(recipe,rec["local"])
            name=spec["color"]["profile"]
            if name.lower().endswith(".icc"):
                path=export_image.profiles().get(name)
                check(path and preview_cache.digest(path)==entry.manifest["icc_sha256"],"输出 ICC 已改变")
            check(files(entry.stage)==entry.hashes,"打样文件已改变")
        except (KeyError,OSError,ValueError,RuntimeError) as exc:
            self.close()
            raise ValueError("原片、配方、ICC 或暂存文件已变化，请重新预览成片") from exc
        return entry
