"""Run Edge against an isolated copy of a local fine-mode import."""
import sys,threading,subprocess,tempfile,os,shutil,json
from pathlib import Path
sys.path.insert(0,'src/scripts')
import review_web as w,workspaces
src=next((p.parent for p in Path("local/processed/review-local/projects").glob("*/imports/*/info.json")
          if (p.parent/"base/report.json").is_file() and json.loads((p.parent/"base/report.json").read_text(
              encoding="utf8")).get("inference",{}).get("segmentation")==w.portrait_masks.VERSION),None)
if src is None:
    raise SystemExit("No local fine import for the browser smoke test")
with tempfile.TemporaryDirectory(dir='local/checks') as tmp,w.bind_server(0,False) as srv:
 srv.desk=w.Desk(Path(tmp).resolve())
 project=workspaces.create(srv.desk.db,"Smoke")["id"]
 _,store=workspaces.lookup(srv.desk.db,project)
 shutil.copytree(src,store/"imports"/src.name)
 desk=srv.open_project(project)
 assert len(desk.items)==1
 assert all(it["fine"] for it in desk.items.values())
 def hashes():
  return {str(p.relative_to(store)):w.preview_cache.digest(p)
          for parent in (store/"imports",desk.assets) for p in parent.rglob("*") if p.is_file()}
 before=hashes()
 threading.Thread(target=srv.serve_forever,daemon=True).start()
 env=dict(os.environ,NODE_PATH=os.environ.get('NODE_PATH',str(Path('local/checks/m24-browser/node_modules').resolve())))
 try:subprocess.run(['node','tests/check_photo_projects.cjs',f'http://127.0.0.1:{srv.server_port}/p/{project}/'],check=True,env=env)
 finally:srv.shutdown()
 assert before==hashes(),"rebuild or restore changed original, recipes or preview bytes"
 print("Exact SHA-256 matches across import and preview files:",len(before))
