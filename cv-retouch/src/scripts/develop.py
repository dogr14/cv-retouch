"""Headless RAW development and loopback desk draft lifecycle."""
import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time
import uuid
from PIL import Image
import raw_develop as raw
import source_io as source
from retouch_core import check,np


def preview(a,d):
    out=source.eight(raw.render(a,d))
    buf=BytesIO()
    Image.fromarray(out).save(buf,"JPEG",quality=89)
    return dict(preview=base64.b64encode(buf.getvalue()).decode(),
                clipped=round(100*(out.max(axis=2)==255).mean(),2),
                histogram=np.histogram(out,bins=32,range=(0,256))[0].tolist(),warnings=[])


class Drafts:
    ttl=1800

    def __init__(self,desk):
        self.desk=desk
        self.pending={}

    def expire(self,token):
        with self.desk.lock:
            self.drop(token)

    def drop(self,token):
        entry=self.pending.pop(token,None)
        if entry:
            entry["timer"].cancel()
            entry["temp"].cleanup()

    def start(self,path,name,sha,*,parent=None):
        check(len(self.pending)<4,"显影暂存已满，请关闭其他显影窗口")
        info=source.probe(path)
        token=uuid.uuid4().hex
        d=raw.defaults(sha)
        if parent:
            old=raw.recipe(path,sha)
            d.update(old,version=2,tone={**raw.EXTRA,**old["tone"]})
        proxy=raw.decode(path,d,True)
        output=dict(draft=token,meta=info,develop=d,redevelop=bool(parent),**preview(proxy,d))
        temp=tempfile.TemporaryDirectory(dir=self.desk.store)
        target=Path(temp.name)/path.name
        if parent:
            shutil.copyfile(path,target)
        else:
            path.rename(target)
        timer=threading.Timer(self.ttl,self.expire,args=(token,))
        timer.daemon=True
        self.pending[token]=dict(path=target,name=name,sha=sha,proxy=proxy,key=(d["wb"]["mode"],d["tone"]["highlights"]),
                                 parent=parent,initial=d,
                                 temp=temp,timer=timer,expires=time.monotonic()+self.ttl)
        timer.start()
        return output

    def run(self,action,data):
        if action=="reopen":
            check(type(data)==dict and data.keys()=={"id"} and isinstance(data["id"],str)
                  and data["id"] in self.desk.items,"请选择当前工程的 RAW")
            key=data["id"]
            key=self.desk.items[key].get("parent",key)
            item=self.desk.items[key]
            path=self.desk.paths[key][0]
            check(path.suffix.lower() in raw.EXT and path.absolute()==path.resolve()
                  and source.sha(path)==item["sha256"] and raw.digest(raw.recipe(path,item["sha256"]))==
                  item["develop_sha256"],"原片或显影配方已变化")
            return self.start(path,item["name"],item["sha256"],parent=key)
        check(type(data)==dict and set(data)==({"draft"} if action=="cancel" else {"draft","develop"}),
              "显影请求字段不正确")
        token=data["draft"]
        entry=self.pending.get(token)
        check(entry and time.monotonic()<entry["expires"],"显影暂存已过期，请重新导入")
        if action=="cancel":
            self.drop(token)
            return dict(cancelled=True)
        d=raw.validate(data["develop"],entry["sha"])
        path=entry["path"]
        if action=="preview":
            key=(d["wb"]["mode"],d["tone"]["highlights"])
            if key!=entry["key"]:
                entry["proxy"]=raw.decode(path,d,True)
                entry["key"]=key
            return preview(entry["proxy"],d)
        check(action=="commit" and source.sha(path)==entry["sha"],"暂存原片已改变")
        parent=entry["parent"]
        if parent:
            check(parent in self.desk.items,"来源照片已移出工作台")
            check(d["version"]==2 and d!=entry["initial"],"请修改显影参数后创建新版本")
        with tempfile.TemporaryDirectory(dir=self.desk.store) as tmp:
            folder=Path(tmp)/"session"
            folder.mkdir()
            src=folder/path.name
            shutil.copyfile(path,src)
            (folder/"develop.json").write_bytes(raw.canonical(d))
            key=self.desk.publish_import(src,entry["name"],new_version=bool(parent))
        self.drop(token)
        return dict(id=key,state=self.desk.state())


def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("probe","preview","render"))
    p.add_argument("--input",required=True,type=Path)
    p.add_argument("--develop",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    path=args.input
    sha=source.sha(path)
    check(path.suffix.lower() in raw.EXT,"请选择 RAW 文件")
    d=raw.validate(json.loads(args.develop.read_bytes()),sha) if args.develop else raw.recipe(path,sha)
    if not args.develop and not path.with_name("develop.json").exists():
        d=raw.defaults(sha)
    info=source.probe(path)
    if args.action!="probe":
        small=args.action=="preview"
        check(args.out and args.out.suffix.lower() in ((".jpg",".jpeg") if small else (".tif",".tiff")),
              "预览请指定新 JPEG，显影请指定新 TIFF")
        a=raw.decode(path,d,small)
        data=base64.b64decode(preview(a,d)["preview"]) if small else raw.tiff(raw.render(a,d))
        with args.out.open("xb") as f:
            f.write(data)
    print(json.dumps(dict(meta=info,develop=d,develop_sha256=raw.digest(d))))


if __name__=="__main__":
    main()

