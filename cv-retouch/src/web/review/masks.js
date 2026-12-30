'use strict';
function createMaskEditor(options={}){
 const N=1024, bytes=N*N/8, ring=$('brushRing');
 const previewing=options.previewing||(()=>false);
 const layers=['背景','头发','身体皮肤','面部皮肤','服装','配饰','全部分区','肤质权重'];
 const colors=['#77859b','#ac95ff','#ffbf69','#65e7cc','#5faaff','#f18ad3','#eeeeee','#91ebcd'];
 const palette=colors.map(c=>c.slice(1).match(/../g).map(s=>parseInt(s,16))),red=[255,55,60];
 const overlay=document.createElement('canvas');
 overlay.width=overlay.height=N;
 const gc=overlay.getContext('2d'),image=gc.createImageData(N,N);
 let region=6,tool='pan',bits,undo=[],redo=[],stroke=null,saving=false,dirty=false,queued=false;
 let local=false,original=null,revision='',savedName='',working=false;
 const list=$('savedSelections'),nameInput=$('selectionName');
 $('jawEditor').onclick=()=>{
  if(!assets?.pipeline||!canLeave())return;
  if(pending().length||assets.newer){toast('请先同步到已保存的照片版本');return;}
  openJawEditor(item.id,assets.pipeline.revision,local?revision:'',savedName);
 };
 const part=$('smartPart'),status=$('smartStatus');
 let prompts=[];
 const pointing=()=>tool==='positive'||tool==='negative';
 function pointStatus(){
  status.textContent=part.value==='point'?'在照片上点选目标，排除点标记误选处。已点 '+prompts.length+' / 16':'';
  update();draw();
 }
 function clearSmart(){
  prompts=[];status.textContent='';$('smartCandidate').value='';$('smartMerge').value='replace';
  part.selectedIndex=0;
 }
 part.onchange=()=>{
  prompts=[];tool=part.value==='point'?'positive':'pan';pointStatus();
 };
 $('popPoint').onclick=()=>{prompts.pop();pointStatus();};
 $('clearPoints').onclick=()=>{prompts=[];pointStatus();};
 $('smartRun').onclick=()=>{
  if(!local||stroke||$('smartRun').disabled)return;
  const payload={id:item.id,part:part.value,mask:versions.mask||''},merge=$('smartMerge').value;
  if(part.value==='point'){
   for(const [key,kind] of [['point','positive'],['negative','negative']])
    payload[key]=prompts.filter(p=>p.kind===kind).map(p=>[p.x,p.y]);
   if($('smartCandidate').value!=='')payload.candidate=+$('smartCandidate').value;
  }
  return transaction(async()=>{
   status.textContent='正在本机计算选区…';
   try{
    const result=await request('regions',payload);
    const grid=Uint8Array.from(atob(result.weights),c=>c.charCodeAt(0));
    if(grid.length!==N*N)throw Error('选区尺寸错误');
    push();
    for(let i=0;i<bits.length;i++){
     bits[i]=merge==='add'?Math.max(bits[i],grid[i]):merge==='remove'?Math.round(bits[i]*(1-grid[i]/255)):grid[i];
    }
    status.textContent='草稿已生成 · '+result.info.model+' · 可用画笔修改，命名后保存';
    changed();
   }catch(err){status.textContent=err.message;throw err;}
  });
 };
 const controls={hardness:'hardValue',flow:'flowValue'};
 let agent=null;
 const agentUrl='local/tasks';
 const agentImage=()=>agent&&(peeking?agent.before:agent.after);
 function agentUI(){
  const a=agent;
  $('agentPanel').hidden=!a;
  $('maskPanel').classList.toggle('agentOn',!!a);
  if(!a)return;
  const s=a.data;
  $('agentVersion').textContent=a.applied?'已加入合成':'草稿 '+s.revision;
  $('agentName').textContent=s.photo+' · '+s.name;
  $('copyTask').hidden=$('agentForm').hidden=$('agentTip').hidden=a.applied;
  $('agentStatus').textContent=a.applied?'已保存到本机图层。请用合成导出保留局部效果。':
   '修改 '+s.changed.toLocaleString()+' 像素 · 选区外 0'+(s.clipped?' · '+s.clipped+' 个像素有通道达到极值':'');
  $('agentUndo').textContent=a.applied?'撤销应用':'撤回一步';
  $('agentCancel').textContent=a.applied?'返回编辑':'取消';
  $('agentApply').textContent=a.applied?'合成导出':'应用';
  const lock=a.busy||previewing();
  $('agentText').disabled=previewing();
  $('agentUndo').disabled=lock||(!a.applied&&!s.undo);
  $('agentCancel').disabled=lock;
  $('agentSend').disabled=lock;
  $('agentApply').disabled=lock||!s.changed;
 }
 $('copyTask').onclick=async()=>{
  if(!agent||agent.applied)return;
  const value='--project '+state.project.id+' --task '+agent.data.task;
  try{await navigator.clipboard.writeText(value);toast('已复制工程编号和任务编号');}
  catch{
   const field=el('textarea','');field.readOnly=true;field.value=value;
   dialog('复制 Agent 任务参数',field);field.select();
  }
 };
 async function decodeAgent(data){
  const img=new Image();img.src='data:image/jpeg;base64,'+data.image;
  await img.decode();delete data.image;return img;
 }
 async function pollAgent(a){
  if(agent!==a||a.polling||a.applied||a.busy)return;
  a.polling=true;
  try{
   const data=await request(a.path+'/poll',{owner:a.owner,since:a.data.revision});
   if(agent!==a||a.busy||!data.image)return;
   const img=await decodeAgent(data);
   if(agent!==a||a.busy||data.revision<=a.data.revision)return;
   a.data=data;a.after=img;$('agentError').textContent='';agentUI();draw();
  }catch(e){if(agent===a)$('agentError').textContent=e.message;}
  finally{a.polling=false;}
 }
 function endAgent(){
  clearInterval(agent.timer);agent=null;working=false;agentUI();sync();
 }
 function toolPreview(panel,read,index){
  const fresh=index===undefined;
  const box=el('div',''),tile=el('button',''),note=el('small',''),compare=el('button','对比');
  const details=panel.closest('details');
  box.className='toolPreview';tile.className='previewTile';
  tile.title='点击切换本层前后效果';tile.disabled=compare.disabled=true;
  note.setAttribute('role','status');
  box.append(tile,note,compare);panel.append(box);
  let ticket=0,maskVersion=0,token,before,after,timer,running=false,queued=false;
  function show(original){
   const image=original?before:after;
   if(!image)return;
   tile.replaceChildren(image);compare.textContent=original?'看效果':'看原样';
   note.textContent=original?'未应用本层':(!fresh&&!assets.pipeline.layers[index].enabled?'模拟启用 · 该层已停用':'局部预览 · 未写入');
  }
  compare.onclick=tile.onclick=()=>show(tile.firstChild===after);
  function visible(){
   return assets&&details.open&&panel.isConnected&&!busy&&!saving&&!working&&
    (fresh?local&&!stroke&&bits?.some(Boolean):$('modal').open);
  }
  async function run(){
   timer=null;
   if(!visible())return;
   if(running){queued=true;return;}
   running=true;queued=false;
   const id=ticket,owner=assets.pipeline,maskId=maskVersion;
   const valid=()=>visible()&&owner===assets.pipeline&&maskId===maskVersion;
   try{
    const data={id:item.id,revision:owner.revision,index,adjust:read()};
    if(token)data.token=token;
    else if(fresh)data.weights=encode(bits);
    const res=await request('tool-preview',data);
    if(!valid())return;
    if(res.expired){
     token=null;queued=true;return;
    }
    const img=await decodeAgent(res);
    const prev=res.before?await decodeAgent({image:res.before}):before;
    if(!valid())return;
    token=res.token;before=prev;
    after=img;tile.disabled=compare.disabled=false;
    show(false);
    if(id!==ticket)note.textContent='更新中…';
   }catch(e){
    if(valid()&&id===ticket){
     token=null;tile.replaceChildren();tile.disabled=compare.disabled=true;
     note.textContent=e.message;
    }
   }finally{
    running=false;
    if(queued&&visible()){queued=false;clearTimeout(timer);timer=setTimeout(run,0);}
   }
  }
  function refresh(reset=false){
   ticket++;
   if(reset){
    clearTimeout(timer);timer=null;queued=false;
    maskVersion++;token=before=after=null;tile.replaceChildren();
    tile.disabled=compare.disabled=true;
   }
   if(!visible()){note.textContent='请先绘制或选择区域';return;}
   note.textContent=token?'更新中…':'正在准备原尺寸局部…';
   if(!timer)timer=setTimeout(run,55);
  }
  details.addEventListener('toggle',()=>refresh());
  panel.addEventListener('input',()=>refresh());
  panel.addEventListener('change',e=>{if(e.target.tagName==='SELECT')refresh();});
  return refresh;
 }
 function toolFields(panel,initial={tool:'dodge',blend:'normal',opacity:60,feather:0,strength:30},index){
  panel.classList.add('toolFields');
  function menu(title,choices,value){
   const label=el('label',title),select=el('select','');
   for(const [key,text] of Object.entries(choices))select.add(new Option(text,key));
   select.value=value;label.append(select);panel.append(label);return select;
  }
  function slider(title,min,max,value){
   const label=el('label',title),input=el('input',''),out=el('output',value);
   Object.assign(input,{type:'range',min,max,value});
   input.oninput=()=>out.value=input.value;
   label.append(input,out);panel.append(label);return input;
  }
  const tool=menu('工具',{dodge:'减淡',burn:'加深',high_pass:'高反差保留',unsharp:'USM 锐化',
   blur:'高斯模糊',grayscale:'去色',invert:'反相',levels:'色阶 · 中间调',curves:'曲线 · 对比度'},initial.tool);
  const mode=menu('混合',{normal:'正常',multiply:'正片叠底',screen:'滤色',overlay:'叠加',
   soft_light:'柔光',darken:'变暗',lighten:'变亮',difference:'差值'},initial.blend);
  const strength=slider('强度',1,100,initial.strength),opacity=slider('不透明度 %',0,100,initial.opacity),
        feather=slider('内羽化',0,64,initial.feather);
  function updateStrength(){strength.disabled=['invert','grayscale'].includes(tool.value);}
  tool.onchange=()=>{updateStrength();mode.value=tool.value==='high_pass'?'soft_light':'normal';};
  updateStrength();
  const read=()=>({tool:tool.value,blend:mode.value,strength:+strength.value,opacity:+opacity.value,feather:+feather.value});
  read.refresh=toolPreview(panel,read,index);
  return read;
 }
 const readTool=toolFields($('toolPanel'));
 async function refreshLayers(previous,next){
  if(assets?.pipeline!==previous)return;
  if(next.mask!==previous.mask||!same(next.params,previous.params))return select(item);
  const owner=assets;
  try{
   let image=null;
   if(next.layers.some(layer=>layer.enabled)){
    const data=await request('pipeline',{id:item.id,action:'compose',revision:next.revision});
    image=await decodeAgent(data);
   }
   if(owner!==assets||owner.pipeline!==previous)return;
   owner.pipeline=next;owner.composite=image;delete owner.newer;
   readTool.refresh(true);
   sync();explorer.refresh();
  }catch(e){
   if(owner===assets){owner.newer=next.revision;sync();}
   throw Error('已保存，刷新失败，请重新载入 · '+e.message);
  }
 }
 $('addTool').onclick=()=>transaction(async()=>{
  const flow=assets.pipeline,adjust=readTool();
  if(flow.layers.length>=8)throw Error('已达 8 层，请先移除图层');
  const saved=await request('selections',{id:item.id,name:nameInput.value.trim()||'精修选区',
   weights:encode(bits),params:versions.current,mask:versions.mask||''});
  const next=await request('pipeline',{id:item.id,revision:flow.revision,action:'add_tool',selection:saved.selection,adjust});
  dirty=false;
  await refreshLayers(flow,next);
  await populate();startLocal(new Uint8Array(N*N));
  toast('已添加，可在处理记录中调整');
 });
 async function agentAction(action){
  const a=agent;
  if(!a||a.busy||previewing())return;
  if(a.applied){
   if(action==='apply'){
    a.busy=true;agentUI();
    try{
     const data=await request('pipeline',{action:'export',id:item.id,revision:assets.pipeline.revision});
     explorer.refresh();dialog('合成导出完成',el('small',data.folder),saveLink(data.url,'retouched.png'),saveLink(data.profile,'profile.json'));
    }catch(e){$('agentError').textContent=e.message;}
    finally{a.busy=false;agentUI();}
    return;
   }
   if(action==='undo'){
    a.busy=true;agentUI();
    try{
     assets.pipeline=await request('pipeline',{id:item.id,action:'undo',revision:assets.pipeline.revision});
     assets.composite=a.previous;
    }catch(e){$('agentError').textContent=e.message;return;}
    finally{a.busy=false;agentUI();}
   }
   endAgent();startLocal(new Uint8Array(N*N));explorer.refresh();return;
  }
  a.busy=true;agentUI();$('agentError').textContent='';
  try{
   const command={expected_revision:a.data.revision,request_id:crypto.randomUUID()};
   if(action==='preview'){
    await request(a.path+'/preview',{...command,text:$('agentText').value});
    $('agentText').value='';
   }else{
    const done=await request(a.path+'/resolve',{...command,owner:a.owner,action});
    if(action==='cancel'){endAgent();return;}
    if(action==='apply'){
     clearInterval(a.timer);
     a.applied=true;assets.pipeline=done.pipeline;assets.composite=a.after;
     explorer.refresh();sync();return;
    }
   }
  }catch(e){
   if(action==='cancel'){endAgent();toast('已退出本页，未释放的交接会自动过期');return;}
   $('agentError').textContent=e.message;
  }finally{
   a.busy=false;
   if(agent===a){agentUI();await pollAgent(a);}
  }
 }
 $('agentForm').onsubmit=e=>{e.preventDefault();return agentAction('preview');};
 for(const op of ['Apply','Undo','Cancel'])$('agent'+op).onclick=()=>agentAction(op.toLowerCase());
 async function timeline(){
  if(!assets||busy||!canLeave())return;
  const flow=assets.pipeline,board=el('div',''),past=el('details','');
  board.className='steps';
  const bar=el('div','');bar.className='row';
  const error=el('small','');error.role='alert';
  let savingStep=false;
  async function change(action,options={}){
   if(savingStep||assets?.pipeline!==flow)return;
   savingStep=true;setBusy(true);
   try{
    const next=await request('pipeline',{id:item.id,revision:flow.revision,action,...options});
    $('modal').close();toast('正在更新画面…',0);
    await refreshLayers(flow,next);
    $('toast').hidden=true;
   }catch(e){error.textContent=e.message;toast(e.message);}
   finally{savingStep=false;setBusy(false);if(local)readTool.refresh();}
  }
  function action(title,method,options,disabled=false){
   const b=el('button',title);b.disabled=disabled;
   b.onclick=()=>change(method,options);return b;
  }
  const save=el('button','下载记录');
  save.onclick=()=>{
   const url=URL.createObjectURL(new Blob([JSON.stringify(flow,null,2)],{type:'application/json'}));
   saveLink(url,'pipeline-v'+flow.revision+'.json').click();setTimeout(()=>URL.revokeObjectURL(url),3000);
  };
  const portrait=el('button','人像试修历史');
  portrait.onclick=()=>{$('modal').close();$('portraitOpen').click();};
  bar.append(action('撤销','undo',{},!flow.undo),action('重做','redo',{},!flow.redo),save,portrait);
  for(const kind of ['cv','layers']){
   flow[kind].forEach((node,index)=>{
    if(kind==='cv'&&index===1&&!item.detail)return;
    const row=el('div',''),options={kind,index};row.className='row';
    const label=el('span',(kind==='cv'?'CV':node.adjust.tool?'工具 '+(index+1):node.legacy?'旧图层 '+(index+1):'Agent '+(index+1))+' · '+node.name);
    const toggle=action(node.enabled?'已启用':'已停用','toggle',options);
    toggle.setAttribute('aria-pressed',String(node.enabled));
    row.append(label,toggle);
    if(kind==='layers'){
     row.style.flexWrap='wrap';
     row.append(action('上移','move',{...options,target:index-1},index===0),
                action('下移','move',{...options,target:index+1},index===flow.layers.length-1),
                action('移除','remove',options));
     if(node.adjust.tool){
      const details=el('details',''),panel=el('div',''),apply=el('button','保存调整');
      details.style.width='100%';
      details.append(el('summary','调整参数 · '+node.adjust.opacity+'%'),panel,apply);
      const read=toolFields(panel,node.adjust,index);
      apply.onclick=()=>change('edit_tool',{index,adjust:read()});
      row.append(details);
     }
    }
    board.append(row);
   });
  }
  past.append(el('summary','历史版本'));
  dialog('处理记录 · V'+flow.revision,bar,board,el('small','按顺序合成。开关和移除会生成新版本，可恢复历史版本。'),past,error);
  try{
   for(const r of await request('pipeline/'+item.id+'/history')){
    const row=el('div','');row.className='row';
    row.append(el('span','V'+r.revision+' · '+r.label),r.revision===flow.revision?el('small','当前'):
     action('恢复','restore',{target:r.revision}));
    past.append(row);
   }
  }catch(e){error.textContent=e.message;}
 }
 for(const [id,label] of Object.entries(controls)){
  const input=$(id);
  input.oninput=()=>{
   $(label).textContent=input.value+'%';
   input.style.setProperty('--fill',100*(input.value-input.min)/(input.max-input.min)+'%');
  };
  input.oninput();
 }
 function startLocal(weights,rev='',name=''){
  clearSmart();

  local=true;original=weights;revision=rev;savedName=name;
  list.value=rev;nameInput.value=name;bits=original.slice();
  undo=[];redo=[];dirty=false;tool='pan';

  $('selectionId').value=rev;$('regionCode').open=false;
  readTool.refresh(true);
  update();repaint();sync();
 }
 async function populate(){
  const rows=await request('selections/'+item.id);
  list.replaceChildren(new Option('新建空白选区',''));
  for(const row of rows)list.add(new Option(row.name+' · '+row.selection.slice(0,8),row.selection));
 }
 async function transaction(fn){
  if(saving||working||previewing())return;
  saving=true;update();
  try{await fn();return true;}catch(e){list.value=revision;toast(e.message,6000);return false;}
  finally{saving=false;sync();if(local&&$('toolPanel').closest('details').open)readTool.refresh();}
 }
 $('selectionMode').onclick=()=>{if(!local&&canLeave())return transaction(async()=>{
  await populate();startLocal(new Uint8Array(N*N));
 });};
 $('protectionMode').onclick=()=>{if(local&&canLeave()){reset();sync();}};
 list.onchange=()=>transaction(async()=>{
  const rev=list.value;
  if(!rev)return startLocal(new Uint8Array(N*N));
  const row=await request('selections/'+item.id+'/'+rev);
  startLocal(Uint8Array.from(atob(row.weights),c=>c.charCodeAt(0)),rev,row.name);
  if(row.mask!==(versions.mask||''))toast('当前保护层与保存时不同。另存选区可使用当前保护层。',6000);
 });
 nameInput.oninput=()=>{changed();explorer.context();};
 function saveLocal(){
  return transaction(async()=>{
   const result=await request('selections',{id:item.id,name:nameInput.value.trim(),weights:encode(bits),
    params:versions[active],mask:versions.mask||''});
   explorer.refresh();await populate();startLocal(bits.slice(),result.selection,nameInput.value.trim());
   toast('局部选区已保存 · '+revision.slice(0,8));
  });
 }
 function isSet(a,i){return a[i>>3]&(128>>(i&7));}
 function encode(a){
  let s='';
  for(let i=0;i<a.length;i+=8192)s+=String.fromCharCode(...a.subarray(i,i+8192));
  return btoa(s);
 }
 async function load(it,rev,loaded){
  loaded.excluded=new Uint8Array(bytes);
  if(rev){
   if(!/^[0-9a-f]{64}$/.test(rev))throw Error('保护层编号无效');
   const res=await fetch(projectPath+'/mask/'+it.id+'/'+rev);
   if(!res.ok)throw Error('无法恢复保护层');
   loaded.excluded=Uint8Array.from(atob((await res.json()).bits),c=>c.charCodeAt(0));
  }
  await Promise.all(['labels','weight'].map(async name=>{
   const img=new Image();img.src=projectPath+'/mask/'+it.id+'/'+name;await img.decode();
   loaded[name]=pixels(img).data;
  }));
 }
 function clipped(it,a){
  if(!it.box||!a.excluded.some(Boolean))return null;
  const [l,t,r,b]=it.box,m=new Uint8Array((r-l)*(b-t));
  let i=0;
  for(let y=t;y<b;y++){
   const offset=Math.floor((y+.5)*N/it.height)*N;
   for(let x=l;x<r;x++)m[i++]=isSet(a.excluded,offset+Math.floor((x+.5)*N/it.width));
  }
  return m;
 }
 function repaint(){
  if(!assets||group!=='mask')return;
  const d=image.data;
  for(let i=0,j=0;i<N*N;i++,j+=4){
   const id=assets.labels[j],marked=isSet(local?assets.excluded:bits,i);
   if(local&&!marked){
    d[j]=45;d[j+1]=242;d[j+2]=208;d[j+3]=bits[i];continue;
   }
   const c=marked?red:palette[region===7?7:id];
   d[j]=c[0];d[j+1]=c[1];d[j+2]=c[2];
   d[j+3]=marked?255:region===7?assets.weight[j]:region===6||region===id?185:0;
  }
  gc.putImageData(image,0,0);
 }
 function redraw(){
  if(queued)return;
  queued=true;requestAnimationFrame(()=>{queued=false;repaint();draw();});
 }
 function paint(x,y,w,h){
  if(group!=='mask'||peeking)return;
  ctx.save();ctx.globalAlpha=+$('opacity').value/100;ctx.imageSmoothingEnabled=false;
  ctx.drawImage(overlay,x,y,w,h);ctx.restore();
  if(local&&part.value==='point'){
   ctx.save();
   for(const p of prompts){
    const add=p.kind==='positive';
    ctx.fillStyle=add?'#067861':'#b8324b';ctx.strokeStyle='white';ctx.lineWidth=1.5;
    ctx.beginPath();ctx.arc(x+w*p.x,y+h*p.y,8,0,2*Math.PI);ctx.fill();ctx.stroke();
    ctx.fillStyle='white';ctx.font='bold 14px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.fillText(add?'+':'−',x+w*p.x,y+h*p.y);
   }
   ctx.restore();
  }
 }
 function update(){
  const lock=saving||working||!assets||busy||previewing();
  $('portraitOpen').disabled=saving||working||busy||previewing()||dirty||!!stroke||!!agent||Boolean(item&&!assets);
  if(agent)agentUI();
  $('jawEditor').disabled=lock||!assets?.pipeline||!!agent;
  $('addTool').disabled=lock||!local||!!assets?.newer||!!stroke||!bits?.some(Boolean)||pending().length>0||!!agent;
  $('pointPanel').hidden=part.value!=='point';
  part.disabled=$('smartMerge').disabled=$('smartCandidate').disabled=lock;
  $('popPoint').disabled=$('clearPoints').disabled=lock||!prompts.length;
  $('smartRun').disabled=lock||!local||(part.value==='point'&&!prompts.some(p=>p.kind==='positive'));
  $('protectionMode').disabled=$('selectionMode').disabled=lock;
  $('protectionMode').setAttribute('aria-pressed',String(!local));
  $('selectionMode').setAttribute('aria-pressed',String(local));
  for(const id of ['selectionSource','hardRow','flowRow'])$(id).hidden=!local;
  $('protectHelp').hidden=local;
  list.disabled=lock||dirty;nameInput.disabled=lock;
  $('regionCode').hidden=!revision;
  document.querySelector('[data-tool=protect]').textContent=local?'添加':'保护笔';
  document.querySelector('[data-tool=restore]').textContent=local?'擦除':'恢复笔';
  $('applyMask').textContent=local?'保存选区':'应用保护层';
  $('maskPanel').hidden=group!=='mask';

  stage.classList.toggle('painting',group==='mask'&&tool!=='pan'&&!previewing());
  ring.hidden=true;
  $('backStroke').disabled=lock||!undo.length;
  $('forwardStroke').disabled=lock||!redo.length;
  $('discardMask').disabled=lock||!dirty;
  $('applyMask').disabled=lock||(local?(!nameInput.value.trim()||!bits?.some(Boolean)||pending().length>0):!dirty);
  $('clearMask').disabled=lock||!bits?.some(Boolean);
  all('[data-tool]').forEach(b=>{b.disabled=lock;b.setAttribute('aria-pressed',String(b.dataset.tool===tool));});
  all('[data-region]').forEach(b=>{
   b.hidden=local&&+b.dataset.region===6;b.disabled=lock;
   b.setAttribute('aria-pressed',String(!local&&+b.dataset.region===region));
  });
 }
 function reset(){
  clearSmart();
  local=false;revision='';original=null;savedName='';
  stroke=null;undo=[];redo=[];bits=assets.excluded.slice();dirty=false;tool='pan';
  readTool.refresh(true);
  assets.clipped=clipped(item,assets);update();repaint();
 }
 function changed(){
  readTool.refresh(true);
  const initial=local?original:assets.excluded;
  dirty=(local&&nameInput.value!==savedName)||bits.some((b,i)=>b!==initial[i]);update();redraw();
  queuePreview();
 }
 function push(){
  undo.push(bits.slice());if(undo.length>30)undo.shift();redo=[];
 }
 function canLeave(){
  if(agent){toast('请先结束当前 Agent 交接');return false;}
  if(saving||working){toast('请等待当前任务完成');return false;}
  if(dirty||stroke){toast('请先保存蒙版或放弃修改');return false;}
  return true;
 }
 $('backStroke').onclick=()=>{redo.push(bits);bits=undo.pop();changed();};
 $('forwardStroke').onclick=()=>{undo.push(bits);bits=redo.pop();changed();};
 $('clearMask').onclick=()=>{push();bits.fill(0);changed();};
 $('discardMask').onclick=()=>{if(local)return startLocal(original,revision,savedName);reset();sync();};
 $('applyMask').onclick=async()=>{
  if(local)return saveLocal();
  saving=true;update();
  try{
   const data=await request('mask',{id:item.id,bits:encode(bits)});
   await request('pipeline',{id:item.id,action:'protect',revision:assets.pipeline.revision,mask:data.mask});
   dirty=false;saving=false;
   await select(item);toast('保护层已应用');
  }catch(e){toast(e.message);}
  finally{saving=false;sync();}
 };
 layers.forEach((name,i)=>{
  const b=el('button',name),swatch=el('i','');
  swatch.style.background=colors[i];b.prepend(swatch);b.dataset.region=i;
  b.onclick=()=>{
   if(local){
    push();
    for(let k=0;k<bits.length;k++)bits[k]=i===7?assets.weight[4*k]:assets.labels[4*k]===i?255:0;
    changed();return;
   }
   region=i;update();redraw();
  };$('regions').append(b);
 });
 all('[data-tool]').forEach(b=>b.onclick=()=>{tool=b.dataset.tool;update();});
 $('opacity').oninput=()=>{paintRange($('opacity'));draw();};
 $('brushSize').oninput=()=>{paintRange($('brushSize'));$('diameter').textContent=$('brushSize').value;};
 $('brushSize').oninput();paintRange($('opacity'));
 function position(e){
  const rect=stage.getBoundingClientRect(),sx=e.clientX-rect.left,sy=e.clientY-rect.top;
  const radius=Math.max(+$('brushSize').value*Math.min(item.width,item.height),Math.hypot(item.width,item.height))/(2*N);
  ring.hidden=pointing();ring.style.left=sx+'px';ring.style.top=sy+'px';
  ring.style.width=ring.style.height=2*radius*zoom+'px';
  return {x:cx+(sx-stage.clientWidth/2)/zoom,y:cy+(sy-stage.clientHeight/2)/zoom,radius};
 }
 function dab(x,y,r){
  const dx=item.width/N,dy=item.height/N;
  for(let j=Math.max(0,Math.floor((y-r)/dy));j<Math.min(N,Math.ceil((y+r)/dy));j++){
   const yy=((j+.5)*dy-y)**2;
   for(let k=Math.max(0,Math.floor((x-r)/dx));k<Math.min(N,Math.ceil((x+r)/dx));k++){
    if(((k+.5)*dx-x)**2+yy>r*r)continue;
    const i=j*N+k,flag=128>>(i&7);
    if(local){
     const distance=Math.sqrt(((k+.5)*dx-x)**2+yy)/r;
     const hard=+$('hardness').value/100,flow=+$('flow').value/100;
     const a=flow*(distance<=hard?1:(1-distance)/(1-hard));
     const base=undo[undo.length-1][i];
     if(tool==='protect')bits[i]=Math.max(bits[i],Math.round(base+(255-base)*a));
     else bits[i]=Math.min(bits[i],Math.round(base*(1-a)));
     continue;
    }
    if(tool==='protect')bits[i>>3]|=flag;else bits[i>>3]&=~flag;
   }
  }
 }
 function enabled(){return !busy&&assets&&group==='mask'&&tool!=='pan'&&!peeking&&!saving&&!working&&!previewing();}
 stage.addEventListener('pointerdown',e=>{
  if(!enabled()||e.button!==0||stroke)return;
  e.stopImmediatePropagation();
  const p=position(e);
  if(p.x<0||p.y<0||p.x>=item.width||p.y>=item.height)return;
  if(local&&pointing()){
   if(prompts.length>=16){toast('最多 16 个提示点');return;}
   prompts.push({kind:tool,x:p.x/item.width,y:p.y/item.height});
   pointStatus();return;
  }
  push();stroke={...p,id:e.pointerId};stage.setPointerCapture(e.pointerId);
  dab(p.x,p.y,p.radius);redraw();
 },true);
 stage.addEventListener('pointermove',e=>{
  if(!enabled())return;
  const p=position(e);
  if(!stroke||stroke.id!==e.pointerId)return;
  const dx=p.x-stroke.x,dy=p.y-stroke.y;
  const count=Math.min(4096,Math.max(1,Math.ceil(Math.hypot(dx,dy)/p.radius*2)));
  for(let i=1;i<=count;i++)dab(stroke.x+dx*i/count,stroke.y+dy*i/count,p.radius);
  stroke={...p,id:e.pointerId};redraw();
 },true);
 stage.addEventListener('lostpointercapture',e=>{
  if(stroke?.id===e.pointerId){stroke=null;changed();}
 });
 stage.addEventListener('pointerleave',()=>ring.hidden=true);
 window.addEventListener('beforeunload',e=>{
  if(dirty||saving||stroke||(agent&&!agent.applied)){e.preventDefault();e.returnValue=true;}
 });
 stage.addEventListener('dblclick',e=>{if(enabled())e.stopImmediatePropagation();},true);
 async function openResource(node){
  if(!assets||!canLeave())return;
  return transaction(async()=>{
   if(node.type==='protect'){
    const res=await fetch(projectPath+'/mask/'+item.id+'/'+node.rev);
    if(!res.ok)throw Error('保护层已失效');
    const restored=Uint8Array.from(atob((await res.json()).bits),c=>c.charCodeAt(0));
    reset();region=7;bits=restored;changed();
    if(dirty)toast('历史保护层预览 · 应用后才会替换当前保护层');
    return;
   }
   await populate();
   let grid=new Uint8Array(N*N),rev='',name='';
   if(node.type==='saved'){
    const row=await request('selections/'+item.id+'/'+node.rev);
    grid=Uint8Array.from(atob(row.weights),c=>c.charCodeAt(0));
    rev=node.rev;name=row.name;
    if(row.mask!==(versions.mask||'')||!same(row.params,versions.current))
     toast('此选区保存于其他参数或保护层。交接时会按当前画面另存。',5500);
   }else if(node.type==='semantic'){
    for(let i=0;i<grid.length;i++)grid[i]=node.index===7?assets.weight[i*4]:assets.labels[i*4]===node.index?255:0;
    name=node.label.replace(/\.png$/,'');
   }
   startLocal(grid,rev,name);
   document.querySelector('aside').scrollTop=0;
  });
 }
 return {timeline,decodeAgent,openResource,load,reset,paint,update,repaint,canLeave,agentImage,blocked:()=>dirty||saving||working||!!stroke};
}
