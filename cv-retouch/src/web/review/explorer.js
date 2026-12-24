'use strict';
// The tree contains logical project resources only. No client path is sent to the server.
function createExplorer(options={}){
 const tree=$('fileList'),query=$('findFile'),handle=$('treeResize'),compact=matchMedia('(max-width:1080px)');
 const previewing=options.previewing||(()=>false);
 const closed=new Set(['protection','exports','beautyTemplates']);
 const drawings={
  arrow:'M9 6l6 6-6 6',folder:'M3 5h7l2 3h9v11H3z M3 10h18',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  mask:'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M12 3v18M12 7h6M12 12h9M12 17h7',
  book:'M5 3h15v18H5zM8 3v18M3 7h3M3 12h3M3 17h3M11 8h6',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  save:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  file:'M6 3h8l5 5v13H6zM14 3v6h5M9 13h7M9 17h7'
 };
 const masks=['背景','头发','身体皮肤','面部皮肤','服装','配饰',null,'肤质权重'];
 const stages={base:'全身肤质',detail:'面部细节'};
 let manifest=null,sequence=0,current='',focusKey='',selectedGroup='',width=Number(stored('explorerWidth',258));
 function icon(key){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
  const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',drawings[key]);
  svg.append(path);return svg;
 }
 function show(open){
  document.body.classList.toggle('treeHidden',!open);
  $('treeToggle').setAttribute('aria-expanded',String(open));
 }
 function resize(w){
  width=clamp(Number.isFinite(w)?w:258,220,380);
  document.documentElement.style.setProperty('--explorer-width',width+'px');
  handle.setAttribute('aria-valuenow',String(width));
  try{localStorage.setItem(storageKey('explorerWidth'),String(width));}catch{}
 }
 resize(width);show(!compact.matches);
 compact.onchange=()=>show(!compact.matches);
 $('treeToggle').onclick=()=>show(document.body.classList.contains('treeHidden'));
 document.addEventListener('keydown',e=>{
  if($('modal').open)return;
  if((e.ctrlKey||e.metaKey)&&e.code==='KeyB'&&!e.target.matches('input,textarea')){
   e.preventDefault();$('treeToggle').click();
  }
  if(e.key==='Escape'&&compact.matches)show(false);
 });
 document.addEventListener('pointerdown',e=>{
  if(compact.matches&&!e.target.closest('#explorer,#treeToggle'))show(false);
 });
 handle.onpointerdown=e=>{handle.setPointerCapture(e.pointerId);e.preventDefault();};
 handle.onpointermove=e=>{if(handle.hasPointerCapture(e.pointerId))resize(e.clientX);};
 handle.ondblclick=()=>resize(258);
 handle.onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
  e.stopPropagation();e.preventDefault();resize(width+(e.key==='ArrowLeft'?-12:12));
 };
 function groupNode(key,label,children){return {key,label,children,type:'folder'};}
 let runs=[],runsPhoto='',runRequest=0;
 const runStates={queued:'等待',running:'运行中',stopping:'正在停止',completed:'完成',cached:'复用',failed:'失败',cancelled:'已停止',interrupted:'已中断'};
 async function removeRun(n){
  const r=n.run;
  if(['queued','running','stopping'].includes(r.state))return toast('请先停止或等待当前运行结束');
  const cancel=el('button','取消'),ok=el('button','删除'),error=el('small','');
  ok.className='danger';cancel.onclick=()=>$('modal').close();
  ok.onclick=async()=>{
   if(ok.disabled)return;
   ok.disabled=cancel.disabled=true;error.textContent='';
   try{
    await request('runs',{action:'delete',id:item.id,run:r.run});
    $('modal').close();
    documents.closeRun(r.run);
    runs=runs.filter(x=>x.run!==r.run);
    render();
    refreshRuns();
    toast('已删除运行记录');
   }catch(e){error.textContent=e.message;ok.disabled=cancel.disabled=false;}
  };
  const row=el('div','row');row.append(cancel,ok);
  dialog('删除运行记录',el('p',n.label),el('small','仅删除这条运行记录及其结果，已导出的成片和当前照片保持不变。'),row,error);
 }
 async function refreshRuns(){
  const id=item?.id,token=++runRequest;
  if(!id)return;
  try{
   const list=await request('runs/'+id);
   if(item?.id!==id||token!==runRequest)return;
   if(runsPhoto===id&&JSON.stringify(list)===JSON.stringify(runs))return;
   runsPhoto=id;runs=list;render();
  }catch{/* Keep the previous timeline available until the desk reconnects. */}
 }
 setInterval(()=>{if(!document.hidden)refreshRuns();},2000);
 function bytes(n){
  return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KiB':n<1073741824?(n/1048576).toFixed(1)+' MiB':(n/1073741824).toFixed(1)+' GiB';
 }
 function showTrash(){
  query.value='';closed.delete('trash');show(true);render();
  tree.querySelector('[data-key="trash"]')?.scrollIntoView({block:'center'});
 }
 async function exportPackage(info,button,error){
  if(busy||!editor.canLeave())return;
  button.disabled=true;error.textContent='正在打包已保存的工程…';
  try{
   const response=await fetch(projectPath+'/api/package/'+info.id,{headers:{'X-Desk':'1'}});
   if(!response.ok)throw Error((await response.json()).error||'工程导出失败');
   const url=URL.createObjectURL(await response.blob());
   const link=document.createElement('a');link.href=url;
   link.download=info.name.replace(/\.[^.]+$/,'')+'.cvproj';link.click();
   setTimeout(()=>URL.revokeObjectURL(url),60000);
   error.textContent='已发起工程包下载';
  }catch(e){error.textContent=e.message;}
  finally{button.disabled=false;}
 }
 async function manage(it,restore=false){
  if(busy||refining||previewing()||!editor.canLeave())return toast('请先完成当前操作');
  const info=restore?it:await request('photos',{action:'inspect',id:it.id});
  const ok=el('button',restore?'恢复工程':'移入回收站'),cancel=el('button','取消'),error=el('small','');
  const actions=el('div','');actions.className='row';actions.append(cancel,ok);error.role='alert';
  const rows=[el('strong',info.name)];
  if(!restore){
   const r=info.records;
   rows.push(el('p',info.ids.length+' 个处理版本 · '+r.layers+' 个图层 · '+r.edit_steps+' 条记录 · '+r.runs+' 次运行'),
    el('p',r.selections+' 个选区 · '+r.masks+' 个保护蒙版 · '+r.exports+' 次导出'),
    el('p','预览 '+bytes(info.previews.bytes)+' · 工作本归档 '+bytes(info.notebooks.bytes)+' · 共 '+info.managed.files+' 个文件'),
    el('small','原片 '+bytes(info.original_bytes)+'、历史资源 '+bytes(info.history.bytes)+' 和导出 '+bytes(info.published.bytes)+' 保留在原位。数据库记录随工程隐藏，回收站仍占磁盘空间。'),
    el('p','当前照片关联的标签页将关闭，请先下载未保存的工作本。'));
   const pack=el('button','导出工程包');
   pack.onclick=()=>exportPackage(info,pack,error);actions.prepend(pack);
   rows.push(el('small','工程包包含原片和已保存的运行记录。只与可信人员共享。'));
   if(info.busy){pack.disabled=ok.disabled=true;error.textContent='请先结束 Agent 交接或等待运行完成';}
  }else rows.push(el('p','恢复关联版本、蒙版、工作本和编辑记录。'));
  ok.className=restore?'primary':'danger';cancel.onclick=()=>$('modal').close();
  const recycle=el('button','真删除 · 移到 Windows 回收站');
  if(restore && info.managed.files){
   recycle.className='danger';actions.prepend(recycle);
   recycle.onclick=()=>runAction('recycle');
  }
  ok.onclick=()=>runAction(restore?'restore':'trash');
  async function runAction(action){
   if(ok.disabled||busy||refining||!editor.canLeave())return;
   if(action==='recycle'&&!confirm(`将 ${info.name} 的 ${info.managed.files} 个专属资源文件移到 Windows 回收站？原片、历史和导出保留。恢复时需先在 Windows 回收站还原文件夹 ${info.id}。`))return;
   recycle.disabled=ok.disabled=cancel.disabled=true;
   try{
    const result=await request('photos',{action,id:info.id,token:info.token,removed:info.removed});
    $('modal').close();state=result.state;query.value='';
    const removed=!restore&&result.ids.includes(item?.id);
    if(!restore)documents.closePhotos(result.ids);
    if(removed||!item){
     runs=[];runsPhoto='';++runRequest;
     if(state.items.length)await openPhoto(state.items[0]);
     else emptyPhotos();
    }else film();
    toast(action==='recycle'?'已移到 Windows 回收站':restore?'已恢复照片工程':'已移入回收站');
   }catch(e){error.textContent=e.message;recycle.disabled=ok.disabled=cancel.disabled=false;}
  };
  dialog(restore?'恢复照片工程':'照片工程与磁盘占用',...rows,actions,error);
 }
 function files(){
  const photos=photoList().map(it=>({type:'photo',key:it.id,label:it.name,it}));
  const roots=[groupNode('photos','照片',photos)];
  if(state.trash?.length)roots.push(groupNode('trash','回收站',state.trash.map(it=>({
   type:'trashed',key:'trash-'+it.id,label:it.name,entry:it,hint:it.removed.slice(0,10)+' · 恢复工程',icon:'folder'
  }))));
  const active=photos.find(p=>(p.it.parent||p.it.id)===(item?.parent||item?.id));
  if(!active||!manifest||manifest.id!==item?.id)return roots;
  const result=[];
  const named=manifest.selections.map(s=>({type:'saved',key:s.selection,label:s.name+'.png',
   hint:s.created+' · '+s.selection.slice(0,8),rev:s.selection,icon:'mask'}));
  result.push(groupNode('saved','我的蒙版',named));
  if(runsPhoto===item?.id){
   result.push(groupNode('agentRuns','Agent 运行记录',runs.map(r=>({
    type:'run',run:r,key:r.run,label:(r.name||('运行 '+r.run.slice(0,6)))+' · '+runStates[r.state]+' '+r.done+'/'+r.total,
    hint:'V'+r.revision+' · '+new Date(r.created).toLocaleString()+(r.current?' · '+r.current:'')+' · '+r.run.slice(0,6),icon:'book'
   }))));
  }
  const outputs=manifest.exports.map(r=>groupNode(r.run,r.created.slice(0,10)+' · '+r.run.slice(0,6),
   r.files.map(name=>({type:'download',key:r.run+name,label:name,
    icon:'save',url:projectPath+'/export/'+r.run+'/'+encodeURIComponent(name)}))));
  result.push(groupNode('exports','导出成片',outputs));
  active.children=result;
  return roots;
 }
 function context(){
  $('documentTag').textContent=editor.agentImage()?'Agent 预览':assets?'V'+assets.pipeline.revision:'';
  $('inspectorName').textContent=editor.agentImage()?'Agent 调整':'蒙版与选区';
  $('projectContext').textContent=editor.agentImage()?'Agent · 局部效果':
    group==='mask'?($('selectionSource').hidden?'保护层':$('selectionName').value||'局部选区'):'单图编辑';
  if(selectedGroup&&selectedGroup!==group){selectedGroup='';current='';mark();}
 }
 function mark(){
  for(const row of tree.querySelectorAll('[data-leaf]')){
   const active=row.dataset.key===current;
   row.setAttribute('aria-selected',String(active||(!current&&row.dataset.key===item?.id)));
   row.classList.toggle('currentPhoto',row.dataset.key===item?.id);
  }
 }
 function render(){
  const old=tree.scrollTop,had=tree.contains(document.activeElement),needle=query.value.trim().toLowerCase();
  tree.replaceChildren();
  const matches=n=>n.label.toLowerCase().includes(needle)||n.children?.some(matches);
  function branch(n,level,parent,filter){
   if(filter&&!matches(n))return;
   const row=el('button','');row.className='entry '+n.type;
   row.setAttribute('role','treeitem');row.setAttribute('aria-level',level);
   row.dataset.key=n.key;row.dataset.parent=parent;row.tabIndex=-1;
   row.title=n.label+(n.hint?' · '+n.hint:'');
   row.style.setProperty('--depth',level-1);
   const expanded=!!needle||!closed.has(n.key);
   if(n.children&&!n.it){
    row.setAttribute('aria-expanded',String(expanded));row.append(icon('arrow'),icon('folder'));
   }else{
    row.dataset.leaf='1';
    if(n.it){
     const pic=new Image();pic.alt='';pic.src=projectPath+'/image/'+n.it.id+'/thumb.jpg';row.append(pic);
    }else row.append(icon(n.icon));
   }
   row.append(el('span',n.label));
   if(n.it&&n.children){
    row.setAttribute('aria-expanded',String(expanded));row.append(icon('arrow'));
   }else if(n.children)row.append(el('small',String(n.children.length)));
   if(n.type==='trashed')row.append(el('small','恢复'));

   if(n.type==='saved')row.append(el('small',n.rev.slice(0,4)));
   if(n.type==='protect'&&versions.mask===n.rev)row.append(el('small','当前'));
   if(n.type==='semantic')row.style.setProperty('--label-color',['#93a3bd','#ac95ff','#ffbf69','#65e7cc','#5faaff','#f18ad3','','#91ebcd'][n.index]);
   row.onfocus=()=>{focusKey=n.key;tree.querySelectorAll('[tabindex="0"]').forEach(b=>b.tabIndex=-1);row.tabIndex=0;};
   row.onclick=()=>{
    if(n.type==='trashed')return manage(n.entry,true).catch(e=>toast(e.message));
    if(n.it&&n.children)documents.photo();
    if(n.children){
     if(needle){query.value='';closed.delete(n.key);}
     else if(expanded)closed.add(n.key);else closed.delete(n.key);
     focusKey=n.key;render();
    }else activate(n).catch(e=>toast(e.message,6000));
   };
   if(n.it){
    const wrap=el('div',''),menu=el('button','…');
    wrap.className='runRow';menu.className='runDelete';menu.type='button';
    menu.title='磁盘占用与回收站';menu.setAttribute('aria-label','管理照片工程 · '+n.label);
    menu.onclick=()=>manage(n.it).catch(e=>toast(e.message));
    row.oncontextmenu=e=>{e.preventDefault();menu.click();};
    wrap.append(row,menu);tree.append(wrap);
   }else if(n.type==='run'){
    const wrap=el('div',''),del=el('button','×');
    wrap.className='runRow';del.className='runDelete';del.type='button';
    del.title='删除运行记录';del.setAttribute('aria-label','删除运行记录 · '+n.label);
    del.onclick=e=>{e.stopPropagation();removeRun(n).catch(err=>toast(err.message,6000));};
    wrap.append(row,del);tree.append(wrap);
   }else tree.append(row);
   if(n.children&&expanded){
    if(!n.children.length&&!needle)tree.append(el('small',n.key==='saved'?'保存的局部选区会显示在这里':n.key==='photos'?'导入照片后会显示在这里':n.key==='agentRuns'?'暂无运行记录':n.key==='styles'?'暂无工程预设':'暂无导出'));
    n.children.forEach(child=>branch(child,level+1,n.key,filter&&!n.label.toLowerCase().includes(needle)));
   }
  }
  files().forEach(n=>branch(n,1,'',!!needle));
  if(!tree.children.length)tree.append(el('small','找不到匹配的文件'));
  const buttons=Array.from(tree.querySelectorAll('button:not(.runDelete)'));
  const target=buttons.find(b=>b.dataset.key===focusKey)||buttons[0];
  if(target){target.tabIndex=0;if(had)target.focus({preventScroll:true});}
  tree.scrollTop=old;mark();context();
 }
 query.oninput=render;
 query.onkeydown=e=>{if(e.key==='ArrowDown')tree.querySelector('button')?.focus();};
 tree.onkeydown=e=>{
  const list=Array.from(tree.querySelectorAll('button:not(.runDelete)')),row=e.target,i=list.indexOf(row);
  if(i<0)return;
  const up=row.getAttribute('aria-expanded');
  if(e.key==='ArrowDown')list[i+1]?.focus();
  else if(e.key==='ArrowUp')list[i-1]?.focus();
  else if(e.key==='ArrowLeft'){
   if(up==='true')row.click();else list.find(b=>b.dataset.key===row.dataset.parent)?.focus();
  }else if(e.key==='ArrowRight'){
   if(up==='false')row.click();else if(up==='true')list[i+1]?.focus();
  }else if(e.key==='Home')list[0]?.focus();
  else if(e.key==='End')list.at(-1)?.focus();
  else return;
  e.stopPropagation();e.preventDefault();
 };
 function nameForm(placeholder,action,submit){
  const form=el('form',''),input=el('input',''),button=el('button',action),error=el('small','');
  form.className='nameForm';button.className='primary';button.type='submit';
  input.type='text';input.required=true;input.maxLength=48;input.placeholder=placeholder;
  input.setAttribute('aria-label',placeholder);input.autocomplete='off';
  error.role='alert';form.append(input,button,error);
  form.onsubmit=async e=>{
   e.preventDefault();if(button.disabled)return;
   const name=input.value.trim();
   if(!name){error.textContent='请输入名称';return;}
   error.textContent='';button.disabled=true;
   try{await submit(name,form);}
   catch(e){error.textContent=e.message;}
   finally{button.disabled=false;}
  };
  return form;
 }
 async function cacheDialog(){
  const info=await request('cache');
  const usage=el('p',''),result=el('small',''),clear=el('button','清理可重建缓存');
  function update(v){
   usage.textContent='磁盘预览 '+bytes(v.preview_bytes)+' / '+bytes(v.preview_limit)+' · '+v.files+' 个文件。内存中的原尺寸节点 '+v.checkpoints+' 个，占用 '+bytes(v.native_bytes)+' / '+bytes(v.native_limit)+'。';
   clear.disabled=!v.files&&!v.checkpoints;
  }
  update(info);
  clear.onclick=async()=>{
   if(clear.disabled)return;
   clear.disabled=true;result.textContent='正在重建并核对预览，可能需要一些时间…';
   try{
    const v=await request('cache',{action:'clear'});
    update(v);
    result.textContent='已清理磁盘预览 '+bytes(v.removed_bytes)+'，释放节点 '+bytes(v.released_native_bytes)+
     (v.skipped.length?'。有 '+v.skipped.length+' 组未通过重建或校验，已保留。':'。');
   }catch(e){result.textContent=e.message;clear.disabled=false;}
  };
  result.role='status';
  const expiry=info.idle_days?'空闲 '+info.idle_days+' 天后可回收。':'未启用按天回收。';
  dialog('当前工程缓存',usage,el('p','每张照片最多 '+info.native_per_photo+' 个原尺寸节点。'+expiry),
   el('p','单独保留的历史数据　运行证据 '+bytes(info.evidence_bytes)+' · 在用照片的工作本归档 '+bytes(info.archive_bytes)),
   el('small','仅清理当前工作区的可重建预览与临时节点。下次打开时自动重建。原片、编辑记录、蒙版、Notebook、导出和回收站均保留。'),clear,result);
 }
 async function projectsDialog(notice=''){
  if(busy||!editor.canLeave())return;
  const active=state.project,rows=el('div','');
  rows.className='projectRows';
  function open(p){
   if(busy||!editor.canLeave())return;
   if(p.id===active.id){$('modal').close();return;}
   location.assign(p.id==='default'?'/':'/p/'+p.id+'/');
  }
  function confirmDelete(p){
   const current=p.id===active.id;
   const cancel=el('button','取消'),ok=el('button','删除工程'),error=el('small','');
   ok.className='danger';error.role='alert';
   cancel.onclick=()=>{$('modal').close();projectsDialog();};
   const actions=el('div','row');actions.append(cancel,ok);
   dialog('删除工程',el('strong',p.name),
    el('p',current?'这是当前打开的工程，删除后将返回默认工程。':'删除后将从工程列表移除。'),
    el('p','该工程中的照片、蒙版、处理记录、预设和导出会一并移除，工程目录移到 Windows 回收站。默认工程和其他工程不受影响。'),
    actions,error);
   ok.onclick=async()=>{
    if(ok.disabled)return;
    if(busy||!editor.canLeave()){error.textContent='请先完成当前操作';return;}
    ok.disabled=cancel.disabled=true;error.textContent='正在删除工程…';
    try{
     await request('projects',{action:'delete',id:p.id});
     $('modal').close();
     try{for(let i=localStorage.length-1;i>=0;i--){const k=localStorage.key(i);if(k&&k.startsWith('/p/'+p.id+'/'))localStorage.removeItem(k);}}catch{}
     if(current){location.assign('/');return;}
     projectsDialog('已删除工程「'+p.name+'」');
    }catch(e){error.textContent=e.message;ok.disabled=cancel.disabled=false;}
   };
  }
  const form=nameForm('新工程名称','新建并打开',async(name,form)=>{
   const p=await request('projects',{name});
   if(form.isConnected&&$('modal').open)open(p);
  });
  const copy=el('button','复制 Agent 工程参数');
  copy.id='copyProject';
  copy.onclick=async()=>{
   const arg='--project '+active.id;
   try{await navigator.clipboard.writeText(arg);copy.textContent='已复制工程参数';}
   catch{const text=el('input','');text.readOnly=true;text.value=arg;copy.replaceWith(text);text.select();}
  };
  const footer=el('div','');footer.className='row projectFooter';
  footer.append(el('small','当前工程 · '+(active.id==='default'?'默认':active.id.slice(0,8))),copy);
  const loadPackage=el('button','导入工程包');
  loadPackage.onclick=()=>{$('modal').close();$('packagePicker').click();};
  const cache=el('button','缓存管理');
  cache.onclick=()=>cacheDialog().catch(e=>toast(e.message));
  const parts=[form,el('small','打开已有工程'),rows];
  if(notice){const status=el('small',notice);status.className='projectStatus';status.role='status';parts.push(status);}
  parts.push(footer,loadPackage,cache);
  dialog('修图工程',...parts);
  try{
   const projects=await request('projects');
   for(const p of projects){
    const wrap=el('div','');wrap.className='projectRow';
    const button=el('button','');button.className='projectOpen';button.dataset.project=p.id;
    const selected=p.id===active.id;
    button.setAttribute('aria-current',String(selected));
    button.append(el('span',p.name),el('small',selected?'当前工程':'打开'));
    button.onclick=()=>open(p);
    wrap.append(button);
    if(p.id!=='default'){
     const del=el('button','删除');del.className='projectDelete';del.type='button';
     del.title='删除工程「'+p.name+'」';del.setAttribute('aria-label','删除工程 · '+p.name);
     del.onclick=e=>{e.stopPropagation();confirmDelete(p);};
     wrap.append(del);
    }
    rows.append(wrap);
   }
  }catch(e){rows.textContent=e.message;}
 }
 $('projects').onclick=()=>projectsDialog();
 function openRecord(n){
  const p=n.preset?.params||versions.current;
  const doc=n.type==='script'?{op:n.op,params:Object.fromEntries(n.keys.map(k=>[k,p[k]]))}:
   {engine:'m1.4',base:baseOf(p),parameters:Object.fromEntries(Object.entries(p).filter(([k])=>!baseKeys.includes(k)))};
  documents.open(n,doc);
 }
 async function activate(n){
  if(busy)return;
  if(compact.matches)show(false);
  if(assets){
   if(n.run)return documents.openRun(n.run);
   if(n.type==='workbook'||(n.url&&/\.(json|ipynb)$/.test(n.label)))return documents.open(n);
   if(['script','recipe','styleFile'].includes(n.type)){openRecord(n);return;}
   if(n.it?.id===item.id){documents.photo();return;}
  }
  if(previewing()&&!n.it)return toast('请先返回照片再继续');
  if(!editor.canLeave())return;
  documents.photo();
  if(n.it){await openPhoto(n.it);return;}
  if(!assets)return;
  if(n.type==='timeline'){await editor.timeline();return;}
  if(n.url){saveLink(n.url,n.label).click();return;}
  const owner=assets;
  const opened=await editor.openResource(n);
  if(!opened||owner!==assets||group!=='mask')return;
  current=n.key;selectedGroup='mask';mark();context();
 }
 async function refresh(){
  const id=item?.id,stamp=++sequence;
  refreshRuns();
  if(manifest?.id!==id){current='';selectedGroup='';manifest=null;}
  render();
  if(!id)return;
  try{
   const response=await request('project/'+id);
   if(stamp!==sequence||item?.id!==id)return;
   manifest=response;render();
  }catch(e){if(stamp===sequence)toast('工程文件载入失败 · '+e.message);}
 }
 $('reloadTree').onclick=refresh;
 return {refresh,context,refreshRuns,showTrash};
}
