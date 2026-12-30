'use strict';
(()=>{
 const p=name=>$('pt'+name), desk=$('portraitDesk'), queue=p('Delivery');
 const labels={skin:'基础磨皮',recovery:'小脸提亮',relief:'眼下与法令纹',sculpt:'明暗塑形',color:'局部肤色',finish:'综合光影'};
 const levels={off:'关',light:'轻柔',balanced:'均衡',strong:'加强'};
 const left=p('Left'),right=p('Right'),strengths={},stages={};
 const call=(action,args={})=>request('portrait',{action,...args});
 const option=(text,value)=>new Option(text,String(value));
 let photo,model,original,patch,active,marks=[],paint=false,changed=false;
 let serial=0,render=0,timer,loading=false,scale=1,x=0,y=0,drag=null,turn=0,autoFit='full';
 const src=name=>projectPath+'/api/portrait/'+photo.id+'/'+model.version+'/'+name+'.png';
 function status(message,error=false){
  p('Status').textContent=message;p('Status').classList.toggle('error',error);
 }
 function controls(){
  const locked=loading||!!model?.progress,view=model?.view;
  const current=!!view&&model.selected===model.version&&!model.error;
  const approved=current&&model.approved===model.version;
  const ready=!locked&&current&&!changed&&!paint&&active==='final'&&p('People').hidden&&view.state==='candidate';
  p('Start').disabled=locked||!model;
  p('Start').textContent=model?.progress?'试修中…':changed?'生成新版本':'一键试修';
  p('Progress').hidden=!model?.progress;
  p('Confirm').disabled=!ready||approved;
  p('Confirm').textContent=approved?'已确认 · 可批量导出':'确认当前候选';
  p('Name').disabled=p('Save').disabled=!ready||!approved;
  p('Restore').disabled=locked||!view||(current&&!changed);
  p('Reset').disabled=locked||!model||model.selected===null;
  p('History').disabled=locked||!model?.history.length;
  p('Subject').disabled=p('Mode').disabled=locked;
  p('Subjects').disabled=locked||!model;
  p('Subjects').textContent=!view?'识别人物':p('People').hidden?'查看选人':'返回对照';
  p('Subjects').title=view?'显示或收起人物编号':'只检测人物，先选人再试修';
  const local=current&&view?.trace.length&&Number(p('Subject').value)===view.subject;
  p('Brush').disabled=locked||!local;
  p('Undo').disabled=locked||!local||!marks.length;
  p('Count').textContent=marks.length?'· '+marks.length+' 个点':'';
  p('Brush').setAttribute('aria-pressed',String(paint));
  right.classList.toggle('paint',paint);
  for(const k in strengths){
   strengths[k].disabled=locked;
   stages[k].disabled=locked||!view?.trace.length;
   stages[k].setAttribute('aria-current',String(active===k));
  }
  p('Final').disabled=locked||!view?.trace.length;
  p('Face').disabled=!view?.rect;
 }
 function draw(){
  if(!desk.open)return;
  for(const canvas of [left,right]){
   const ratio=devicePixelRatio||1;
   const w=Math.round(canvas.clientWidth*ratio),h=Math.round(canvas.clientHeight*ratio);
   if(canvas.width!==w)canvas.width=w;
   if(canvas.height!==h)canvas.height=h;
   const ctx=canvas.getContext('2d');
   ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,w,h);
   if(!original)continue;
   const z=scale*ratio;
   const [a,b]=toSource(1,0);
   ctx.setTransform(a*z,-b*z,b*z,a*z,Math.round(w/2-(a*x+b*y)*z),Math.round(h/2-(a*y-b*x)*z));
   ctx.imageSmoothingEnabled=z<2;
   ctx.drawImage(original,0,0,photo.width,photo.height);
   if(canvas===right){
    if(patch){
     const [u,v,r,s]=model.view.rect;
     ctx.clearRect(u,v,r,s);ctx.drawImage(patch,u,v);
    }
    if(paint||changed){
     ctx.lineWidth=1.5/scale;ctx.strokeStyle='#8bdcff';ctx.fillStyle='#3298db28';
     for(const m of marks){
      ctx.beginPath();ctx.arc(m.x,m.y,m.radius,0,Math.PI*2);ctx.fill();ctx.stroke();
     }
    }
   }
  }
  p('Zoom').textContent=Math.round(scale*devicePixelRatio*100)+'%';
 }
 function toSource(a,b){
  if(turn===1)return [-b,a];
  if(turn===-1)return [b,-a];
  return turn===2?[-a,-b]:[a,b];
 }
 function fit(face=false){
  const v=face&&model?.view;
  autoFit=v?'face':'full';turn=v?.turn||0;
  const [a,b,r,s]=v?.face||[0,0,photo.width,photo.height];
  const [w,h]=Math.abs(turn)===1?[s-b,r-a]:[r-a,s-b];
  x=(a+r)/2;y=(b+s)/2;
  scale=.98*Math.min(left.clientWidth/w,left.clientHeight/h);draw();
 }
 function zoomTo(next,dx=0,dy=0){
  autoFit=null;
  next=clamp(next,.005,12);
  x=clamp(x+dx*(1/scale-1/next),0,photo.width);
  y=clamp(y+dy*(1/scale-1/next),0,photo.height);scale=next;draw();
 }
 for(const c of [left,right]){
  const point=e=>toSource(e.offsetX-c.clientWidth/2,e.offsetY-c.clientHeight/2);
  c.onwheel=e=>{e.preventDefault();zoomTo(scale*Math.exp(-e.deltaY*.0015),...point(e));};
  c.onpointerdown=e=>{
   if(!original||e.button!==0)return;
   if(c===right&&paint&&!p('Brush').disabled){
    if(marks.length===32)return status('已达到 32 个调整点。请先撤销部分点位。',true);
    const [a,b]=point(e),u=Math.floor(x+a/scale),v=Math.floor(y+b/scale);
    if(u<0||v<0||u>=photo.width||v>=photo.height)return;
    marks.push({x:u,y:v,radius:+p('Radius').value,percent:+p('Amount').value});dirty();return;
   }
   c.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,x,y];
  };
  c.onpointermove=e=>{
   if(!drag||!c.hasPointerCapture(e.pointerId))return;
   const [dx,dy]=toSource(e.clientX-drag[0],e.clientY-drag[1]);
   autoFit=null;
   x=clamp(drag[2]-dx/scale,0,photo.width);
   y=clamp(drag[3]-dy/scale,0,photo.height);draw();
  };
  c.onlostpointercapture=()=>{drag=null;};
 }
 p('Fit').onclick=()=>fit();p('Face').onclick=()=>fit(true);
 p('Minus').onclick=()=>zoomTo(scale/1.4);p('Plus').onclick=()=>zoomTo(scale*1.4);
 p('Zoom').onclick=()=>zoomTo(1/devicePixelRatio);
 new ResizeObserver(()=>{if(original&&autoFit)fit(autoFit==='face');else draw();}).observe(p('Frames'));
 function dirty(){
  changed=true;controls();draw();status('调整尚未应用。生成新版本后再比较。');
 }
 for(const k of ['Amount','Radius']){
  const slider=p(k);
  slider.oninput=()=>{slider.nextElementSibling.textContent=slider.value+(k==='Radius'?' px':'%');};
  slider.oninput();
 }
 p('Brush').onclick=()=>{
  paint=!paint;p('People').hidden=true;controls();draw();
  status(paint?'点击右图标记减弱范围，拖动左图可同步平移。':'滚轮同步缩放，拖动画面平移。');
 };
 p('Undo').onclick=()=>{marks.pop();dirty();};
 p('Local').ontoggle=()=>{if(!p('Local').open){paint=false;controls();draw();}};
 p('Subject').onchange=()=>{marks=[];paint=false;dirty();};
 function recipe(){return {version:'M6.7',steps:Object.fromEntries(Object.keys(labels).map(k=>[k,strengths[k].value]))};}
 function showRecipe(value){
  for(const k in labels)strengths[k].value=value?.steps[k]||'';
 }
 p('Mode').onchange=()=>{
  const pick=p('Mode').value;
  if(pick==='fixed')showRecipe(model.trial);
  if(pick==='adaptive')showRecipe(model.view?.adaptive?model.view.recipe:null);
  if(pick==='custom'&&!strengths.skin.value)showRecipe(model.trial);
  if(pick.startsWith('recipe'))showRecipe(model.recipes[+pick.slice(6)].recipe);
  dirty();
  if(pick==='adaptive')status('系统将在试修时逐步选择力度，改动下方档位将切换为固定配方。');
 };
 async function picture(url){
  const img=new Image();img.src=url;await img.decode();return img;
 }
 async function display(k){
  const token=++render;
  p('People').hidden=true;
  const trace=model?.view?.trace||[];
  const step=k==='final'?trace.at(-1):trace.find(t=>t.stage===k);
  active=null;controls();
  try{
   const image=step?.image?await picture(src(step.image)):null;
   if(token!==render)return;
   patch=image;active=k;
   const caption=k==='final'?(model?.view?.message||'原片'):'至'+labels[k];
   p('Label').textContent=model?.view?'V'+(model.version+1)+' · '+caption:'试修预览';
   draw();controls();
  }catch{
   if(token===render){patch=null;draw();status('预览不可用，已显示原片。请刷新后重试。',true);}
  }
 }
 p('Final').onclick=()=>display('final');
 p('Subjects').onclick=()=>{
  if(!model.view)return update('identify',{},true);
  const image=p('People');
  if(image.hidden)image.src=src('subjects');
  image.hidden=!image.hidden;paint=false;controls();draw();
 };
 for(const [key,name] of Object.entries(labels)){
  const row=el('div',''),button=el('button',name),select=el('select','');
  row.className='ptLine';button.append(el('small',''));
  button.onclick=()=>display(key);
  const automatic=option('自动','');automatic.disabled=true;select.add(automatic);
  for(const [value,title] of Object.entries(levels))select.add(option(title,value));
  select.setAttribute('aria-label',name+'强度');
  select.onchange=()=>{
   for(const k in strengths)if(!strengths[k].value)strengths[k].value=model.trial.steps[k];
   p('Mode').value='custom';dirty();
  };
  row.append(button,select);p('Stages').append(row);
  strengths[key]=select;stages[key]=button;
 }
 function details(){
  const v=model.view,t=v?.decision;
  p('Mode').replaceChildren(option('自适应 · 逐人分析','adaptive'),option('固定 · 试修配方','fixed'),
    option('固定 · 自定义','custom'),...model.recipes.map((r,i)=>option('已存 · '+r.name,'recipe'+i)));
  p('Mode').value=v&&!v.adaptive?'custom':'adaptive';
  showRecipe(v?.recipe);
  p('Subject').replaceChildren(option('自动选择',''));
  for(const person of v?.people||[]){
   const opt=option('人物 '+person.id+(person.eligible?'':' · 不可用'),person.id);
   opt.disabled=!person.eligible;p('Subject').add(opt);
  }
  p('Subject').value=v?.subject||'';
  if(!v?.trace.length&&v?.state!=='selection')p('Subject').value='';
  p('History').replaceChildren(option('当前版本 · 刷新',''));
  for(const h of model.history){
   const label='V'+(h.revision+1)+' · '+h.label+(h.exports?' · 已导出 × '+h.exports:'');
   const opt=option(label,h.revision);
   opt.disabled=!h.trial;
   p('History').add(opt);
  }
  p('History').value=model.version??'';
  for(const k in labels){
   const step=v?.trace.find(s=>s.stage===k);
   stages[k].lastChild.textContent=step?step.changed.toLocaleString()+' px':'—';
   stages[k].title=t?.reasons[k]||'';
  }
  const basis=p('Basis').querySelector('div');
  p('Basis').hidden=!t;basis.replaceChildren();
  if(t){
   basis.append(el('p',t.reason));
   const m=t.measurements;
   if(m){
    basis.append(el('div','眼距 '+Math.round(m.eye_px)+' px · 亮度 '+Math.round(m.y50)+' · 纹理 '+m.texture.toFixed(2)+' · 检测 '+m.detector.toFixed(2)));
    for(const k in labels)basis.append(el('div',labels[k]+' · '+levels[t.recipe.steps[k]]+'　'+t.reasons[k]));
   }
  }
  const accepted=model.approved!==null?'已确认 V'+(model.approved+1)+'。':'';
  const exported=model.history.find(h=>h.revision===model.version)?.exports||0;
  p('Hint').textContent=accepted+(exported?'已导出 '+exported+' 次。':'')+(v?.spot_count?v.spot_count+' 个疑点未处理。':'')+'以原片独立试修，不叠加手动图层。';
 }
 async function update(action='state',args={},reset=false){
  const ticket=++serial;
  ++render;clearTimeout(timer);loading=true;paint=false;controls();
  if(action==='start')status('正在提交试修…');
  if(action==='confirm')status('正在核验候选与原片…');
  try{
   const result=await call(action,{id:photo.id,...(action==='state'?{}:{revision:model.revision}),...args});
   if(ticket!==serial||!desk.open)return;
   model=result;
   if(model.progress){
    status(model.progress+'…');controls();
    timer=setTimeout(()=>update('state',{},reset),650);return;
   }
   changed=false;marks=Array.from(model.view?.marks||[]);
   const v=model.view;
   details();
   patch=null;active=null;p('People').hidden=true;
   if(!model.error&&v?.trace.length){
    const image=await picture(src('original'));
    if(ticket!==serial)return;
    original=image;
   }
   if(reset||!original)fit(!!v?.rect);
   if(model.error){
    draw();p('Label').textContent='原片';status(model.error,true);
   }else{
    const caption=v?v.message+(v.trace.length?' · '+v.changed.toLocaleString()+' 像素':''):'先选试修方式，系统将自动定位人物。';
    status(action==='save'?'配方已保存，其他照片可在试修方式中选择。':caption+(v?.decision?'　'+v.decision.reason:''));
    await display('final');
    if(ticket!==serial)return;
    if(['selection','skip_selection'].includes(v?.state)){p('People').src=src('subjects');p('People').hidden=false;}
   }
  }catch(e){
   if(ticket!==serial)return;
   status('操作未完成 · '+e.message+'。可重新打开试修刷新。',true);
   if(['state','start','identify'].includes(action)){patch=null;active=null;p('Label').textContent='原片';draw();}
  }finally{
   if(ticket===serial){loading=false;controls();}
  }
 }
 async function focusPhoto(next){
  const token=++serial;clearTimeout(timer);++render;
  photo=next;original=patch=model=active=null;marks=[];paint=changed=false;
  p('Photo').value=next.id;p('People').hidden=true;p('Name').value='';
  p('Local').open=p('Basis').open=false;loading=true;controls();draw();status('正在载入原片…');
  try{
   const image=await picture(projectPath+'/image/'+next.id+'/original.jpg');
   if(token!==serial)return;
   original=image;fit();
   await update('state',{},true);
  }catch(e){if(token===serial)status('无法载入原片，请刷新工程。',true);}
 }
 p('Start').onclick=()=>{
  const adaptive=p('Mode').value==='adaptive';
  const subject=+p('Subject').value||null;
  update('start',{subject,adaptive,recipe:adaptive?null:recipe(),marks},!model.view?.rect||subject!==model.view.subject);
 };
 p('History').onchange=()=>update('state',p('History').value===''?{}:{version:+p('History').value},true);
 p('Confirm').onclick=()=>update('confirm',{version:model.version});
 p('Restore').onclick=()=>model.version===model.selected&&!model.error?
  update('state'):update('restore',{version:model.version});
 p('Reset').onclick=()=>update('restore',{version:null},true);
 p('Save').onclick=()=>update('save',{version:model.version,name:p('Name').value.trim()});
 p('Photo').onchange=()=>focusPhoto(state.items.find(it=>it.id===p('Photo').value));
 p('Import').onclick=()=>{desk.close();$('portraitPicker').click();};
 p('Close').onclick=()=>desk.close();
 desk.onclose=()=>{
  ++serial;++render;clearTimeout(timer);model=patch=original=drag=null;
  p('People').removeAttribute('src');p('People').hidden=true;
  for(const c of [left,right])c.width=1;
  explorer.refresh();
 };
 $('portraitOpen').onclick=()=>{
  if(busy||!editor.canLeave())return;
  if(!item)return $('portraitPicker').click();
  const photos=photoList();
  if(!photos.some(it=>it.id===item.id))photos.unshift(item);
  p('Photo').replaceChildren(...photos.map(it=>option(it.name,it.id)));
  desk.showModal();focusPhoto(item);
 };
 let exporting=false,batchSerial=0;
 queue.oncancel=e=>{if(exporting)e.preventDefault();};
 queue.onclose=()=>{if(desk.open&&model&&!changed&&!loading&&!model.progress)update('state',{version:model.version});};
 p('Done').onclick=()=>queue.close();
 p('Batch').onclick=async()=>{
  const seq=++batchSerial;
  queue.showModal();p('Queue').replaceChildren();p('Export').disabled=p('All').disabled=true;
  const report=p('Report');report.textContent='读取已确认版本…';
  try{
   const {photos}=await call('approved');
   if(batchSerial!==seq||!queue.open)return;
   const entries=photos.map(row=>{
    const label=el('label',''), input=el('input',''),out=el('small','');
    input.type='checkbox';input.disabled=row.busy;
    label.append(input,el('span',row.name+' · V'+(row.version+1)+(row.busy?' · 试修中':'')),out);
    p('Queue').append(label);
    return {input,out,target:{id:row.id,version:row.version,revision:row.revision}};
   });
   const available=entries.filter(t=>!t.input.disabled);
   const selected=()=>entries.filter(t=>t.input.checked);
   function refresh(){
    const n=selected().length;
    p('Export').disabled=!n||n>50;p('All').disabled=!available.length;
    p('All').textContent=n===available.length&&n?'取消全选':'全选';
    report.textContent=entries.length?'已选 '+n+' / '+entries.length+' · 每批最多 50 张':'当前工程尚无确认版本。请先确认候选。';
   }
   p('Queue').onchange=refresh;
   p('All').onclick=()=>{
    const checked=selected().length!==available.length;
    for(const row of available)row.input.checked=checked;
    refresh();
   };
   refresh();
   p('Export').onclick=async()=>{
    const chosen=selected();if(exporting||!chosen.length)return;
    exporting=true;p('Done').disabled=p('Export').disabled=p('All').disabled=true;
    for(const e of available)e.input.disabled=true;
    report.textContent='正在核验并导出 '+chosen.length+' 张…';
    try{
     const {results}=await call('export',{targets:chosen.map(e=>e.target)});
     let ok=0;
     for(const r of results){
      const e=chosen.find(entry=>entry.target.id===r.id);
      if(r.error)e.out.textContent=r.error;
      else{
       const a=el('a','下载 PNG');a.href=r.url;a.download='';e.out.replaceChildren(a);ok++;
      }
     }
     report.textContent='已导出 '+ok+' 张 · 失败 '+(results.length-ok)+' 张。可在「导出成片」查看记录。';
    }catch(e){report.textContent=e.message;}
    finally{p('Done').disabled=false;exporting=false;}
   };
  }catch(e){report.textContent=e.message;}
 };
})();
