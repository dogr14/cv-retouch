'use strict';
function createDocuments(preview={}){
 const tabs=$('docTabs'),pane=$('docPane'),workspace=pane.parentElement,docs=new Map();
 let active=null,split=false,sequence=0;
 const lines=v=>Array.isArray(v)?v.join(''):String(v??'');
 const pretty=v=>JSON.stringify(v,null,2);
 function node(tag,cls,text=''){
  const n=el(tag,text);n.className=cls;return n;
 }
 function button(label,fn,cls=''){
  const b=node('button',cls,label);b.onclick=fn;return b;
 }
 function save(name,obj){
  const python=/\.py$/i.test(name);
  const url=URL.createObjectURL(new Blob([python?obj:pretty(obj)],{type:python?'text/plain':'application/json'}));
  saveLink(url,name).click();setTimeout(()=>URL.revokeObjectURL(url),3000);
 }
 function show(doc){
  if(active!==doc)preview?.clear?.();
  clearTimeout(active?.timer);
  active=doc;
  doc?.watch?.();
  for(const d of docs.values()){
   d.panel.hidden=d!==doc;
   d.tab.setAttribute('aria-pressed',String(d===doc));
  }
  $('photoTab').setAttribute('aria-pressed',String(!doc));
  pane.hidden=!doc;
  $('splitDoc').disabled=!doc;
  $('splitDoc').setAttribute('aria-pressed',String(split&&!!doc));
  workspace.classList.toggle('reading',!!doc);
  workspace.classList.toggle('divided',!!doc&&split);
  (doc?.tab||$('photoTab')).scrollIntoView({block:'nearest',inline:'nearest'});
 }
 function photo(name){
  if(name)$('photoTab').textContent=name;
  show(null);
 }
 function close(d){
  clearTimeout(d.timer);
  d.panel.remove();d.tab.parentElement.remove();docs.delete(d.key);
  if(active===d)photo();
 }
 function attached(d){
  return item?.id===d.id&&assets?.pipeline.revision===d.revision&&!assets?.newer;
 }
 function highlight(text,python=false){
  const pre=node('pre','sourceText');
  // Tokenize into text nodes. Never interpret document HTML or load linked code.
  const pattern=python?/#[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b(?:import|from|as|return|if|elif|else|for|in|while|with|def|class|try|except|finally|raise|async|await|True|False|None|and|or|not|pass|yield)\b|\b\d+(?:\.\d+)?\b/g:
   /"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b/g;
  let pos=0,count=0;
  for(const match of text.matchAll(pattern)){
   if(++count>15000)break;
   const token=match[0],end=match.index+token.length;
   const cls=token.startsWith('#')?'comment':/^["']/.test(token)?
    (!python&&/^\s*:/.test(text.slice(end,end+30))?'property':'string'):/^-?\d/.test(token)?'number':'keyword';
   pre.append(text.slice(pos,match.index),node('span','tok-'+cls,token));pos=end;
  }
  pre.append(text.slice(pos));return pre;
 }
 function sourceViewer(d){
  const python=/\.py$/i.test(d.name);
  d.bar.append(el('small',python?'Python · 只读':'JSON · 只读'));
  d.body.append(highlight(python?d.data:pretty(d.data),python));
  if(!python&&Array.isArray(d.data?.steps)&&d.data.scope){
   d.bar.append(button('查看工作本',async()=>{
    if(!attached(d))return toast('请载入对应版本');
    try{await open({type:'workbook',label:d.data.pipeline?'人像方案.ipynb':'调色方案.ipynb',key:'plan-'+d.key,plan:d.data});}
    catch(e){toast(e.message);}
   }));
  }
 }
 function imageCaption(text){
  const candidate=/^c(\d+)-/.exec(text);
  const base=text.replace(/^c\d+-/,'');
  let label=text;
  if(/after(?:-crop)?\.(?:png|jpe?g)$/i.test(base))label='调整后';
  else if(/before(?:-crop)?\.(?:png|jpe?g)$/i.test(base))label='底图';
  if(candidate)label='候选 '+candidate[1]+' · '+label;
  if(/-crop\./.test(base))label+=' · 局部';
  return label;
 }
 function renderOutputs(container,outputs,context={}){
  const list=outputs||[],images=new Map(),hidden=new Set();
  for(const o of list){
   const data=o.data||{},mime=['image/png','image/jpeg'].find(k=>data[k]);
   if(!mime)continue;
   const text=lines(data['text/plain']??o.text);
   images.set(text,{text,src:'data:'+mime+';base64,'+lines(data[mime]),caption:imageCaption(text)});
  }
  for(const text of images.keys()){
   if(/(^|-)before(?:-crop)?\.(?:png|jpe?g)$/i.test(text)&&images.has(text.replace('before','after')))hidden.add(text);
  }
  container.replaceChildren();
  for(const o of list){
   const data=o.data||{},text=lines(data['text/plain']??o.text);
   const mime=['image/png','image/jpeg'].find(k=>data[k]);
   if(mime){
    if(hidden.has(text))continue;
    const entry=images.get(text);
    const image=el('img','');image.alt=text;image.loading='lazy';image.src=entry.src;
    const fig=button('',()=>{
     if(!preview?.showResult)return;
     if(active&&!split){split=true;show(active);}
     preview.showResult({src:entry.src,alt:entry.text,run:context.run||'',
      title:[context.title,entry.caption].filter(Boolean).join(' · ')});
    },'cvImage');
    fig.title='点击在左侧查看';
    fig.append(image,el('span',entry.caption));container.append(fig);
    continue;
   }
   if(!text)continue;
   let headline='输出';
   try{
    const r=JSON.parse(text),m=r.metrics;
    if(r.action==='compare'){
     const reached=r.best_error<=r.input.target.tolerance;
     headline=(r.winner?'推荐候选 '+r.winner:'保留底图')+' · '+(reached?'已达标':'未达标')+' · 目标 '+r.goal.toFixed(3)+' · 误差 '+r.best_error.toFixed(3);
     container.append(node('div','cvResult',headline));
     if(r.winner_plan)container.append(button('下载推荐方案',()=>save('winner.json',r.winner_plan),'winnerPlan'));
     const reason={improved:'更接近目标',failed_checks:'检查未通过',unchanged:'像素未变',no_improvement:'未改善'};
     for(const c of r.candidates)container.append(node('small','trialLine',
      (r.winner===c.index?'✓ ':'')+'C'+c.index+'  ·  '+c.actual+'  ·  '+(reason[c.reason]||c.reason)));
     headline='查看决策记录 · 容差 '+r.input.target.tolerance;
    }else if(r.action==='proportions'){
     const {measurements:q,notes,trials}=r.report;
     const line=value=>container.append(node('small','proportionLine',value));
     const val=n=>n==null?'缺测':n.toFixed(2);
     container.append(node('div','cvResult',trials.length?'试调建议 · '+trials.length+' 项':'仅分析 · 保留原图'));
     if(q.eyes)line('五眼（平均眼宽）　'+q.eyes.segments_in_eye_widths.map(val).join(' / '));
     if(q.thirds)line('上、中、下庭（像素）　'+[q.thirds.upper_px,q.thirds.middle_px,q.thirds.lower_px].map(val).join(' / '));
     if(q.jaw)line('下颌宽 / 脸宽　'+val(q.jaw.width_to_face));
     if(q.shoulders)line('脸宽 / 肩宽　'+val(q.shoulders.face_to_shoulders)+'　下巴到肩线 / 肩宽　'+val(q.shoulders.chin_gap_to_shoulders));
     for(const t of trials)line((t.value>0?'+':'')+t.value+'%　'+t.reason);
     for(const note of notes)line(note);
     headline='查看测量值与试调方案';
    }else if(m){
     const checks=m.after&&!m.passed?'未通过 '+Object.keys(m.checks).filter(k=>!m.checks[k]).join(', '):'检查通过';
     headline=m.after?checks+' · 改动 '+m.changed.toLocaleString()+' 像素':'选区 '+m.before.pixels.toLocaleString()+' 像素';
    }
    else if(r.action==='analyze')headline='人像分析 · 查看指标和建议';
   }catch{/* Plain text from a saved document. */}
   const detail=el('details','');detail.append(el('summary',headline),el('pre',text));container.append(detail);
  }
 }
 const liveStates=['queued','running','stopping'];
 const states={queued:'等待',running:'运行中',stopping:'正在停止',completed:'已完成',cached:'复用',failed:'失败',
               skipped:'已跳过',cancelled:'已停止',interrupted:'服务中断'};
 const runPath=(id,run)=>'runs/'+id+'/'+run;
 const timeOf=run=>new Date(run.created).toLocaleTimeString('zh-CN',{hour12:false});
 const labelOf=r=>(r.name?r.name+' · ':'')+'V'+r.revision+' · '+timeOf(r)+' · '+r.run.slice(0,5);
 function resultImage(outputs){
  const info=JSON.parse(outputs[0].data['text/plain']);
  const target=info.action==='compare'&&info.winner?'c'+info.winner+'-after.jpg':
   info.metrics?.after?'after.jpg':info.action==='compare'&&info.candidates.length?'c1-before.jpg':'before.jpg';
  const o=outputs.find(x=>x.data['text/plain']===target)||outputs.find(x=>x.data['image/png']);
  if(!o)throw Error('该步骤没有可比较的图像');
  const mime=o.data['image/jpeg']?'image/jpeg':'image/png';
  const image=node('img','localImage');image.src='data:'+mime+';base64,'+lines(o.data[mime]);
  return image;
 }
 function cellLabel(c,i,live){
  if(!live)return c.cell_type==='markdown'?'说明':c.cell_type==='code'?'代码':'记录';
  const names={baseline:'底图与选区',analysis:'人像分析',review:'候选比较'};
  if(c.id==='analysis'){
   try{if(JSON.parse(lines(c.source)).action==='proportions')return '人像比例分析';}catch{return names.analysis;}
  }
  if(c.id==='review'){
   try{if(JSON.parse(lines(c.source)).action==='proof')return '全流程对比';}catch{return '审阅';}
  }
  if(Object.hasOwn(names,c.id))return names[c.id];
  const ops={frequency:'分频磨皮',smooth:'保留纹理磨皮',local:'局部调整',grade:'影调调整',tone:'色调',
             heal:'瑕疵修补',clone:'仿制',liquify:'局部液化',reshape:'局部形变',color:'分区调色',tool:'局部工具',levels:'色阶',dodge:'减淡',
             burn:'加深',blur:'模糊',high_pass:'高反差保留',unsharp:'锐化',grayscale:'去色',invert:'反相',
             color_balance:'色彩平衡',curves:'曲线',selective_color:'可选颜色',hsl:'色相与饱和度',
             split_tone:'分离色调',gradient_map:'渐变映射',channel_mixer:'通道混合'};
  try{
   const {op,sculpt,adjust}=JSON.parse(lines(c.source)).step;
   if(op==='beauty'){
    const parts={eye_size:'眼睛大小',jaw_width:'下颌宽度',cheek_width:'脸颊宽度',chin_length:'下巴长度',
                 eye_spacing:'眼距',outer_canthus_lift:'外眼角',nose_width:'鼻翼宽度',lip_height:'唇高',mouth_width:'嘴宽',
                 neck_length:'颈长',neck_width:'颈宽',shoulder_width:'肩宽',waist_width:'腰宽',upper_arm_width:'上臂宽度'};
    return Object.keys(adjust).map(k=>parts[k]||k).join(' · ');
   }
   if(op==='local'&&sculpt)return '明暗塑形';
   return Object.hasOwn(ops,op)?ops[op]:op;
  }catch{return '步骤 '+(i+1);}
 }
 function notebook(d){
  const book=d.data,binding=book.metadata?.changzhao;
  if(!Array.isArray(book.cells))throw Error('无效的 Notebook');
  const cv=book.nbformat===4&&binding?.runtime==='changzhao.cv/1'&&book.cells.every(c=>c.cell_type==='code');
  const canRun=cv&&binding.id===d.id&&binding.project===state.project.id&&binding.revision===assets?.pipeline.revision&&binding.recipe===assets?.pipeline.recipe;
  const label=node('small','runLabel',d.run?'读取进度…':canRun?'仅预览 · 未写入照片':'只读记录');
  label.role='status';d.bar.append(label);
  const path=runPath(d.id,d.run),rows=new Map(),actions=[];
  const meter=node('progress','runProgress');meter.hidden=true;
  let pending=false,watching=false,finished=false;
  const previous=node('select','referenceRun');
  previous.setAttribute('aria-label','对比运行记录');
  previous.add(new Option('选择对照记录',''));
  previous.hidden=true;
  async function references(){
   const list=await request('runs/'+d.id);
   for(const r of list){
    if(r.run!==d.run&&r.state==='completed'&&r.recipe===binding.recipe)
     previous.add(new Option(labelOf(r),r.run));
   }
   previous.hidden=previous.options.length<2;
  }
  async function compare(row){
   const ref=previous.value;
   if(!ref||!row.outputs)return;
   try{
    const other=await request(runPath(d.id,ref)+'/'+row.cell.id);
    if(active!==d||previous.value!==ref)return;
    const panel=node('div','runCompare');
    for(const [title,out] of [[previous.selectedOptions[0].text,other.outputs],['本次 · '+d.run.slice(0,5),row.outputs]]){
     const col=node('div','');col.append(el('small',title),resultImage(out));panel.append(col);
    }
    dialog('历史对比 · '+row.title,panel);
   }catch(e){toast('无法对比该步骤 · '+e.message);}
  }
  function updateCompare(row){
   row.compare.hidden=!previous.value||!row.outputs?.some(o=>o.data?.['image/png']||o.data?.['image/jpeg']);
  }
  function availability(){
   for(const b of actions)b.disabled=pending;
   for(const row of rows.values())updateCompare(row);
  }
  previous.onchange=availability;
  async function submit(mode,cell){
   if(!attached(d)||binding.recipe!==assets.pipeline.recipe)return toast('请载入对应照片的当前版本');
   if(pending)return;
   pending=true;availability();
   try{
    const r=await request('runs',{action:'submit',id:d.id,revision:d.revision,binding,mode,cell,name:d.name,
     cells:book.cells.map(({id,source})=>({id,source}))});
    explorer.refreshRuns();
    if(active===d&&attached(d))await openRun(r);
   }catch(e){toast(e.message);}
   finally{pending=false;availability();}
  }
  const stop=button('停止',async()=>{
   stop.disabled=true;
   try{await request('runs',{id:d.id,action:'cancel',run:d.run});}
   catch(e){toast(e.message);stop.disabled=false;}
  },'stopRun');
  stop.hidden=true;
  if(canRun){
   const runAll=button('全部运行',()=>submit('all'),'runAll');
   actions.push(runAll);d.bar.append(runAll);
  }
  if(d.run){
   d.bar.append(stop,previous,meter);
   references().catch(()=>{});
   d.download.onclick=async()=>{
    try{save(d.name,await request(path+'/notebook'));}catch(e){toast(e.message);}
   };
  }
  book.cells.forEach((cell,i)=>{
   const section=node('section','cvCell'),head=node('div','cellHead');
   const out=node('div','cellOutput'),title=cellLabel(cell,i,cv);
   const status=el('small',cell.outputs?.length?'已保存':cv?'未运行':'');
   const row={section,cell,title,status,out,compare:button('对比',()=>compare(row))};
   row.compare.hidden=true;rows.set(cell.id,row);
   head.append(node('span','cellNo',String(i+1).padStart(2,'0')),el('strong',title),status,row.compare);
   if(canRun){
    const run=button(d.run||cell.outputs?.length?'▶ 重跑':'▶ 运行',()=>submit('cell',cell.id),'runCell');
    run.title='仅计算此步骤，自动解析前序输入';
    const from=button('从此重跑',()=>submit('from',cell.id));
    const through=button('运行至此',()=>submit('through',cell.id));
    head.append(run);actions.push(run,from,through);
    row.options=node('div','cellOptions');row.options.append(from,through);
    section.tabIndex=0;
    section.onkeydown=e=>{if(e.key==='Enter'&&e.shiftKey){e.preventDefault();run.click();}};
   }
   section.append(head);
   const source=lines(cell.source);
   if(cell.cell_type==='code'){
    const code=node('details','cellCode');
    code.append(el('summary',canRun?'步骤参数与运行范围':cv?'查看步骤参数':'查看代码'));
    if(row.options)code.append(row.options);
    code.append(highlight(source,book.metadata?.language_info?.name==='python'));
    section.append(code);
   }else section.append(el('pre',source));
   section.append(out);d.body.append(section);
   if(cell.outputs?.length)renderOutputs(out,cell.outputs,{title,run:d.run});
  });
  async function watch(){
   if(watching||finished||active!==d||!d.run)return;
   watching=true;
   try{
    const status=await request(path);
    const live=liveStates.includes(status.state);
    const done=status.cells.filter(r=>['completed','cached'].includes(r.state)).length;
    meter.max=status.cells.length;meter.value=done;meter.hidden=!live;
    label.textContent=states[status.state]+' · '+done+'/'+status.cells.length+(status.error?' · '+status.error:'');
    stop.hidden=!live;stop.disabled=status.state==='stopping';
    pending=live;availability();
    for(const step of status.cells){
     const row=rows.get(step.id);
     row.section.dataset.state=step.state;
     row.status.textContent=states[step.state]+(step.state==='completed'?' · '+step.elapsed+' s':'');
     if(!row.outputs&&['completed','cached'].includes(step.state)){
      const response=await request(path+'/'+step.id);
      if(!docs.has(d.key))return;
      row.outputs=response.outputs;renderOutputs(row.out,row.outputs,{title:row.title,run:d.run});
      updateCompare(row);
     }
    }
    finished=!live;
   }catch(e){label.textContent='同步失败，正在重试 · '+e.message;}
   finally{
    watching=false;
    if(!finished&&active===d)d.timer=setTimeout(watch,1000);
   }
  }
  if(d.run){pending=true;availability();d.watch=watch;}
 }
 function openRun(r){
  return open({run:r,key:r.run,label:'运行 '+r.run.slice(0,6)+'.ipynb'});
 }
 async function open(n,data){
  if(!assets)return;
  const id=item.id,revision=n.run?.revision??assets.pipeline.revision,name=n.label;
  if(n.run&&n.run.id!==id)return;
  const key=JSON.stringify([id,revision,n.key]);
  if(docs.has(key))return show(docs.get(key));
  if(n.run)data=await request(runPath(id,n.run.run)+'/book');
  if(n.type==='workbook'){
   const plan=n.portrait?await request('notebook/portrait'):n.plan;
   data=await request('notebook',{action:'build',id,revision,plan,template:n.template});
  }
  if(n.url){
   const response=await fetch(n.url);
   if(!response.ok)throw Error('文件读取失败');
   data=await response.json();
  }
  if(!assets||id!==item.id||(!n.run&&revision!==assets.pipeline.revision))return;
  if(docs.has(key))return show(docs.get(key));
  const d={id,revision,key,data,name,run:n.run?.run,bar:node('div','docBar'),panel:node('div','docPanel'),body:node('div','docBody')};
  d.tab=button(name,()=>show(d));d.tab.title=item.name+' · V'+revision+' · '+name;
  d.download=button('下载',()=>save(name,d.data));
  d.bar.append(node('small','docOrigin',item.name+'  /  V'+revision));
  d.panel.append(d.bar,d.body);
  if(/\.ipynb$/i.test(name))notebook(d);else sourceViewer(d);
  d.bar.append(d.download);
  const group=node('div','docTab');group.append(d.tab,button('×',()=>close(d),'closeDoc'));
  tabs.append(group);pane.append(d.panel);docs.set(key,d);show(d);
 }
 $('openDoc').onclick=()=>$('docPicker').click();
 $('docPicker').onchange=async e=>{
  const file=e.target.files[0];e.target.value='';
  if(!file)return;
  try{
   if(!/\.(json|ipynb|py)$/i.test(file.name)||file.size>64*1024*1024)throw Error('请打开 64 MB 以内的 JSON、Python 或 Notebook');
   const text=await file.text();
   const data=/\.py$/i.test(file.name)?text:JSON.parse(text);
   await open({key:'local'+(++sequence),label:file.name},data);
  }catch(err){toast(err.message);}
 };
 function closeRun(run){
  for(const d of Array.from(docs.values()))if(d.run===run)close(d);
 }
 $('photoTab').onclick=()=>photo();
 $('splitDoc').onclick=()=>{split=!split;show(active);};
 tabs.onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
  const choices=Array.from(tabs.querySelectorAll('button:not(.closeDoc)'));
  const next=choices[(choices.indexOf(e.target)+(e.key==='ArrowLeft'?-1:1)+choices.length)%choices.length];
  next.focus();next.click();e.preventDefault();
 };
 function closePhotos(ids){
  for(const d of Array.from(docs.values()))if(ids.includes(d.id))close(d);
 }
 return {open,photo,openRun,closeRun,closePhotos};
}
