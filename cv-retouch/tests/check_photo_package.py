"""Run CLI and browser transfers only between isolated temporary workspaces."""
import sys,threading,subprocess,tempfile,os,shutil,json
from pathlib import Path
sys.path.insert(0,'src/scripts')
import review_web as w,workspaces,local_agent
import base64,hashlib,time
from color_agent import compose
def prepare(d,key):
 p=d.items[key]["params"]
 mask=d.save_mask(dict(id=key,bits=base64.b64encode(bytes([128])+bytes(131071))))["mask"]
 sel=d.save_selection(dict(id=key,params=p,weights=base64.b64encode(b"\xff"*1048576),name="area",mask=mask))["selection"]
 d.process_steps(dict(action="open",id=key,params=p,mask=mask))
 d.process_steps(dict(action="add_tool",id=key,revision=0,selection=sel,adjust=dict(tool="grayscale",opacity=20,blend="normal",feather=0,strength=50)))
 payload=dict(action="submit",id=key,revision=1,mode="cell",cell="review",
              plan=dict(pipeline="portrait/1",scope=dict(whole=True),protect=[],steps=[dict(op="grade",ev=.1)]))
 run=d.timeline.submit(payload)["run"]
 for _ in range(1000):
  result=d.timeline.get(key,run)
  if result["state"] not in ("queued","running","stopping") and not getattr(d.timeline,"executing",None):break
  time.sleep(.02)
 assert result["state"]=="completed",result.get("error")
 return run
def pixels(d,key):
 f=d.pipeline(key)
 return hashlib.sha256(compose(d,f,f.view(f.read()))).hexdigest()

src=next((p.parent for p in Path("local/processed/review-local/projects").glob("*/imports/*/info.json")
          if (p.parent/"base/report.json").is_file() and json.loads((p.parent/"base/report.json").read_text(
              encoding="utf8")).get("inference",{}).get("segmentation")==w.portrait_masks.VERSION),None)
if src is None:
    raise SystemExit("No local fine import for package tests")
with tempfile.TemporaryDirectory(dir='local/checks') as tmp,w.bind_server(0,False) as srv:
 root=Path(tmp).resolve()
 srv.desk=w.Desk(root)
 projects=[workspaces.create(srv.desk.db,title)["id"] for title in ("Source","CLI","Browser")]
 _,store=workspaces.lookup(srv.desk.db,projects[0])
 shutil.copytree(src,store/"imports"/src.name)
 a,b,c=[srv.open_project(p) for p in projects]
 key=src.name
 run=prepare(a,key)
 threading.Thread(target=srv.serve_forever,daemon=True).start()
 try:
  target=str(root/"migration.cvproj")
  args=["--port",str(srv.server_port),"--project"]
  print(local_agent.package_command(["export",target,"--id",key,*args,projects[0]])["bytes"],"bytes")
  local_agent.package_command(["import",target,*args,projects[1]])
  assert a.pipeline(key).read()==b.pipeline(key).read()
  assert a.timeline.get(key,run,"review")==b.timeline.get(key,run,"review")
  book=b.timeline.get(key,run,"book")
  binding=book["metadata"]["changzhao"]
  assert binding["project"]==projects[1]
  outputs=w.agent_notebook.dispatch(b,dict(action="run",id=key,revision=1,binding=binding,
      cells=w.agent_notebook.sources(book),cell="review"))["outputs"]
  saved=a.timeline.get(key,run,"review")["outputs"]
  def hash_result(rows):
   return json.loads(rows[0]["data"]["text/plain"])["metrics"]["pixel_sha256"]
  assert hash_result(saved)==hash_result(outputs) and saved[1:]==outputs[1:]
  print("Notebook review rerun OK",hash_result(outputs))
  original=pixels(a,key)
  assert pixels(b,key)==original
  b.process_steps(dict(id=key,action="undo",revision=1))
  assert pixels(b,key)!=original
  b.process_steps(dict(id=key,action="redo",revision=2))
  assert pixels(b,key)==original
  reopened=w.Desk(b.store,project=projects[1])
  reopened.boot()
  assert pixels(reopened,key)==original and reopened.pipeline(key).read()["revision"]==3
  print("CLI, saved evidence, undo, redo, restart and exact composition OK",original)
  env=dict(os.environ,NODE_PATH=os.environ.get('NODE_PATH',str(Path('local/checks/m24-browser/node_modules').resolve())))
  urls=[f"http://127.0.0.1:{srv.server_port}/p/{project}/" for project in (projects[0],projects[2])]
  subprocess.run(["node","tests/check_photo_package.cjs",*urls],env=env,check=True)
  assert pixels(c,key)==original
 finally:
  srv.shutdown()
  for desk in (a,b,c):
   desk.timeline.close()
