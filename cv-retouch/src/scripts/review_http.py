"""HTTP transport for Jingxu. Resolve each request through the owning server."""
import base64
from contextlib import closing
from http.server import BaseHTTPRequestHandler
import json
import re
import shutil
import socket
import sqlite3
import tempfile
from urllib.parse import quote, unquote, urlsplit

import numpy as np

import agent_links
import agent_notebook
import export_image
import layer_preview
import photo_package
from project_paths import WEB
from retouch import check
from review_preview import proxy
import workspaces

FILES = {"original.jpg","base.jpg","thumb.jpg","crop.png","raw.png","mask1.png","mask2.png"}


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
            except sqlite3.Error as exc:
                self.database_error(exc)
                return None
            except (OSError,ValueError,KeyError,RuntimeError):
                pass
        self.reply(dict(error="工程不存在或暂不可用"),404)
        return None

    def database_error(self, exc):
        # Extended SQLite result codes keep the primary code in the low byte.
        code = getattr(exc, "sqlite_errorcode", 0) & 0xff
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return self.reply(dict(error="工程数据库正忙，请稍后刷新并核对当前状态"), 503)
        return self.reply(dict(error="工程数据库操作失败，请保留工程并检查记录"), 500)

    def do_GET(self):
        try:
            self.read_resource()
        except sqlite3.Error as exc:
            self.database_error(exc)
        except json.JSONDecodeError:
            self.reply(dict(error="工程记录无法解析，请保留原文件并检查备份"), 500)

    def read_resource(self):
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
        except sqlite3.Error as exc:
            self.database_error(exc)
        except OSError:
            self.reply(dict(error="本地文件暂不可用"),400)
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:
            msg=str(exc)
            if re.search(r"[a-zA-Z]:[\\/]|\\\\|/(?:home|mnt|tmp)/",msg):
                msg="本地处理失败，请检查输入和模型配置"
            self.reply(dict(error=msg),400)
        except Exception as exc:
            self.reply(dict(error="处理失败 "+type(exc).__name__),500)
