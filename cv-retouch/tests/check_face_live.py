"""Opt-in loopback integration check. Uses a disposable Desk with the actual DSC_2692."""
import base64,json,sys,threading,subprocess,tempfile
from types import SimpleNamespace
from pathlib import Path
sys.path.insert(0,'src/scripts')
import review_web as w
import color_agent,face_replay,local_grade,style_m14
from benchmark_face import save, contact_step, contact_selection, CONTACT_SOURCE
from local_agent import call
src=Path('local/inputs/DSC_2692.png').resolve()
assert w.metadata(src)[0]['sha256']==CONTACT_SOURCE
path=Path('local/processed/review-local/refined/m1.7.1')/CONTACT_SOURCE[:24]/'detail/recipe.json'
with tempfile.TemporaryDirectory(dir='local/checks') as tmp,w.bind_server(0,False) as srv:
 root=Path(tmp).resolve()
 d=w.Desk(root)
 rec=w.read(path)
 key=rec['source']['sha256'][:24]
 d.add(src,path.parent.parent/'base',path,src.name)
 d.items[key]['fine']=True
 srv.desk=d
 thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
 try:
  dest=Path(sys.argv[1])
  dest.mkdir()
  def cli(name,*opts):
   return json.loads(subprocess.check_output([sys.executable,'-B','-X','utf8','src/scripts/'+name+'.py',
                       *opts,'--id',key,'--port',str(srv.server_port)],encoding='utf8'))
  plan='config/natural_jaw.json'
  version='face_slim/3' if '--curve' in sys.argv else 'face_slim/2'
  if '--shadow' in sys.argv:
   version='face_slim/4'
  if '--extended' in sys.argv:
   version='face_slim/5'
  v=cli('local_agent','color','open','--out',str(root/'out'))
  if '--mesh-proof' in sys.argv:
   flow=d.pipeline(key)
   weights=base64.b64encode(contact_selection((1024,1024))).decode()
   scope=d.save_selection(dict(**flow.job(v),name='下颌交界',weights=weights))
   plan=str(root/'mesh-proof.json')
   save(Path(plan),dict(pipeline='portrait/1',scope=scope,steps=[dict(contact_step(),version=version)]))
  task=cli('agent_notebook','--plan',plan,'--revision',str(v['revision']),'--export-png','--out',str(root/'out'))
  export=d.store/'exports'/task['run']
  profile=w.read(export/'profile.json')
  expected=profile['metrics']['pixel_sha256']
  assert expected==color_agent.pixel_digest(export/'retouched.png')
  save(dest/'profile.json',profile)
  bundle=export/'face-replay'
  assert expected==face_replay.digest(face_replay.replay(bundle,style_m14.load(bundle/'input.png',False)))
  print('Notebook OK',expected,flush=True)
  if '--mesh-proof' in sys.argv:
   assert profile['metrics']['face_slim']['version']==version
   if '--extended' in sys.argv:
    import benchmark_shadow as bs
    data=w.read(bundle/'face-slim.json')
    frame=style_m14.load(bundle/'input.png',False)
    with bs.Image.open(bundle/'scope.png') as im:
     grid=bs.np.array(im)
    ctx=data['context']
    comparison={}
    for variant in ('face_slim/4','face_slim/5'):
     output=frame.copy()
     step=dict(data['step'],version=variant)
     stats=bs.face_slim.render(output,grid,ctx,step)
     sub=dest/variant[-1]
     sub.mkdir()
     report=bs.inspect(sub,'DSC_2692',CONTACT_SOURCE,frame,output)
     report.update(geometry=stats,coverage=bs.coverage(report['texture_px']),
                   trace=bs.trace(frame,grid,ctx,step,'DSC_2692'),sha256=face_replay.digest(output))
     comparison[variant]=report
    assert comparison[version]['sha256']==expected
    save(dest/'coverage.json',comparison)
   save(dest/'summary.json',dict(sha256=expected,exact=['review','png','face-replay'],review='待确认'))
   sys.exit(0)
  flow=d.pipeline(key)
  def render(view):
   return face_replay.digest(color_agent.compose(d,flow,view))
  first=render(v)
  def edit(v,*args):
   return cli('local_agent','pipeline','--revision',str(v['revision']),*args)
  accepted=edit(v,'--face-slim',plan)
  assert render(accepted)==expected!=first
  undo=edit(accepted,'--undo')
  assert not undo['layers'] and render(undo)==first
  redo=edit(undo,'--redo')
  assert render(redo)==expected
  print('Layer + undo/redo OK',flush=True)
  new=edit(redo,'--face-slim',plan)
  assert len(new['layers'])==1 and render(new)==expected
  _,rows,_=d.local_job(dict(id=key,layers=flow.enabled(new)),baseline=flow.job(new))
  frame,skin=d.local_frame(flow.job(new),None)
  record=local_grade.freeze(dest,frame,rows,skin)
  save(dest/'local.json',record)
  restored=local_grade.restore(dest/'local.json',w.read(dest/'local.json'))
  frame,skin=d.local_frame(flow.job(new),None)
  local_grade.render(frame,restored,skin)
  assert face_replay.digest(frame)==expected
  print('Local freeze + replay OK',flush=True)
  commit=call(srv.server_port,'pipeline',dict(action='export',id=key,revision=new['revision']))
  out=d.store/'exports'/commit['run']
  assert color_agent.pixel_digest(out/'retouched.png')==expected
  saved=style_m14.main(SimpleNamespace(command='replay',input=src,recipe=out/'recipe.json',
                                       out=root/'replay',full=True))
  assert saved['full_written'] and color_agent.pixel_digest(root/'replay'/'retouched.png')==expected
  print('M1.4 export + replay OK',flush=True)
  weights=base64.b64encode(contact_selection((1024,1024))).decode()
  scope=d.save_selection(dict(**flow.job(new),name='下颌交界',weights=weights))
  save(root/'contact.json',dict(pipeline='portrait/1',scope=scope,steps=[contact_step()]))
  updated=edit(new,'--face-slim',str(root/'contact.json'))
  contact=render(updated)
  assert len(updated['layers'])==1 and updated['geometry']['controls'][0]['index']==6
  assert contact!=expected and render(edit(updated,'--undo'))==expected
  if '--mesh' in sys.argv:
   selected=dict(contact_step(),version=version)
   save(root/'mesh.json',dict(pipeline='portrait/1',scope=scope,steps=[selected]))
   mesh=edit(flow.view(flow.read()),'--face-slim',str(root/'mesh.json'))
   actual=render(mesh)
   assert actual!=contact and mesh['geometry']['version']==version
   check=edit(mesh,'--undo')
   assert render(check)==expected
   assert render(edit(check,'--redo'))==actual
   save(dest/'mesh.json',dict(geometry=mesh['geometry'],sha256=actual,exact=['undo','redo']))
   print('Mesh layer + undo/redo OK',flush=True)
  save(dest/'summary.json',dict(before=first,after=expected,undo=undo['revision'],redo=redo['revision'],
       update=new['revision'],contact=contact,geometry=updated['geometry'],
       exact=['notebook','png','face-replay','layer','undo','redo','replace','local-replay','m14-replay','undo-contact'],
       review='待确认'))
  print('Selected jaw + undo OK',flush=True)
 finally:
  srv.shutdown()
  d.timeline.close()
