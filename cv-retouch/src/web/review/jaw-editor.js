'use strict';
function openJawEditor(id,revision,selection,name){
 const root=el('div','');root.className='jawEditor';
 const stage=el('div','');stage.className='jawStage';
 const canvas=el('canvas',''),gc=canvas.getContext('2d');
 canvas.setAttribute('aria-label','下颌曲线控制点');stage.append(canvas);
 const controls=el('div','');controls.className='jawControls';
 root.append(stage,controls);
 function row(){
  const node=el('div','');node.className='seg';controls.append(node);return node;
 }
 function button(parent,text,fn){
  const b=el('button',text);b.type='button';b.onclick=fn;parent.append(b);return b;
 }
 function select(title,values){
  const label=el('label',title),s=el('select','');
  for(const [key,text] of values)s.add(new Option(text,key));
  label.append(s);controls.append(label);return s;
 }
 function slider(min,max,step,value){
  const label=el('label',''),s=el('input',''),out=el('span','');
  Object.assign(s,{type:'range',min,max,step,value});
  label.append(out,s);controls.append(label);return {s,out};
 }
 const side=select('人物方向',[['right','人物右侧'],['left','人物左侧']]);
 const usage=selection?select('已保存 · '+name,[['weight_map','按画笔深浅控制强度'],['selection','限制搜索范围']]):null;
 controls.append(el('small',selection?'已启用选区和当前保护层':'自动定位 · 沿用当前保护层'));
 const views=row(),buttons={};
 let curve=null,previousCurve=null,images={},mode='edit',point=2,drag=null,loading=false,summary='';
 for(const [key,text] of Object.entries({edit:'曲线',before:'调整前',after:'效果',motion:'位移'})){
  buttons[key]=button(views,text,()=>{mode=key;sync();});
 }
 const tip=el('p','');controls.append(tip);
 const points=row(),knots=Array.from({length:5},(_,i)=>button(points,String(i+1),()=>{
  point=i;mode='edit';sync();
 }));
 const offset=slider(-1,1,.1,0),weight=slider(0,100,1,100),width=slider(.25,3,.25,2);
 const generate=row();
 const preview=button(generate,'生成预览',()=>run(false));
 const optimize=button(generate,'自动优化',()=>run(false,true));optimize.className='primary';
 optimize.title='比较多条曲线，保留已有偏移、权重和保护层';
 const compare=row();
 const prior=button(compare,'查看优化前',()=>{mode=mode==='prior'?'after':'prior';sync();});
 const undo=button(compare,'撤销优化',()=>{
  curve=previousCurve;invalidate();summary='已恢复优化前的曲线，可重新生成预览。';sync();
 });
 const actions=row();
 const reset=button(actions,'重置曲线',()=>{
  curve.offset_px.fill(0);curve.weights.fill(1);invalidate();
 });
 const file=el('input','');file.type='file';file.accept='.json';file.hidden=true;controls.append(file);
 const restore=button(actions,'导入曲线',()=>file.click());
 file.onchange=async()=>{
  const input=file.files[0];file.value='';
  if(!input||loading||!curve)return;
  loading=true;summary='正在核对曲线来源…';sync();
  try{
   if(input.size>8192)throw Error('曲线文件过大');
   const saved=JSON.parse(await input.text());
   if(saved?.base!==curve.base)throw Error('请确认照片、版本、人物方向与选区用法和导出时一致。');
   const data={id,revision,side:side.value,parser:'zoom6',curve:saved,draft:true};
   if(usage)data[usage.value]=selection;
   const r=await request('agent-jaw',data);
   if(r.state!=='draft')throw Error(r.reason||'无法导入曲线');
   curve=r.curve;point=2;invalidate();
   summary='曲线已导入，生成预览后可比较效果。';
  }catch(err){summary='导入失败 · '+err.message;}
  finally{loading=false;sync();}
 };
 const save=button(actions,'导出曲线',()=>{
  const a=document.createElement('a');
  const url=URL.createObjectURL(new Blob([JSON.stringify(curve,null,2)],{type:'application/json'}));
  a.href=url;a.download='jaw-'+id.slice(0,8)+'-'+side.value+'.json';a.click();
  setTimeout(()=>URL.revokeObjectURL(url),3000);
 });
 const info=el('div','');info.className='jawInfo';info.role='status';controls.append(info);
 function locationOf(i,offset){
  const [x,y]=curve.points[i],[nx,ny]=curve.normals[i];
  return [x+nx*offset-curve.crop[0]+.5,y+ny*offset-curve.crop[1]+.5];
 }
 function tintMotion(img){
  const overlay=el('canvas','');
  overlay.width=img.width;overlay.height=img.height;
  const ctx=overlay.getContext('2d');
  ctx.drawImage(img,0,0);
  const pixels=ctx.getImageData(0,0,img.width,img.height),p=pixels.data;
  for(let i=0;i<p.length;i+=4){
   p[i+3]=Math.round(230*Math.sqrt(p[i]/255));
   p[i]=20;p[i+1]=255;p[i+2]=223;
  }
  ctx.putImageData(pixels,0,0);
  return overlay;
 }
 function draw(compare=false){
  gc.clearRect(0,0,canvas.width,canvas.height);
  if(compare){gc.drawImage(images.before,0,0);return;}
  const img=images[mode==='edit'?'before':mode];
  if(!img)return;
  if(mode==='motion')gc.drawImage(images.before,0,0);
  gc.drawImage(img,0,0);
  canvas.style.cursor=mode==='edit'?'crosshair':mode==='before'?'default':'pointer';
  if(mode!=='edit')return;
  const scale=canvas.width/Math.max(1,canvas.getBoundingClientRect().width);
  const coords=curve.offset_px.map((v,i)=>locationOf(i,v));
  gc.lineWidth=1.5*scale;gc.strokeStyle='#69ffe6';
  gc.beginPath();coords.forEach(([x,y],i)=>i?gc.lineTo(x,y):gc.moveTo(x,y));gc.stroke();
  coords.forEach(([x,y],i)=>{
   gc.beginPath();gc.moveTo(...locationOf(i,-curve.limit_px));gc.lineTo(...locationOf(i,curve.limit_px));
   gc.strokeStyle=i===point?'#ffd470':'#ffffffaa';gc.stroke();
   gc.beginPath();gc.arc(x,y,(4+curve.weights[i]*3)*scale,0,2*Math.PI);
   gc.fillStyle=i===point?'#ffd470':'#69ffe6';gc.fill();gc.strokeStyle='#183337';gc.stroke();
  });
 }
 function sync(){
  const locked=loading||!curve;
  side.disabled=loading;if(usage)usage.disabled=loading;
  for(const [key,b] of Object.entries(buttons)){
   b.disabled=locked||(key!=='edit'&&!images[key]);b.setAttribute('aria-pressed',String(key===mode));
  }
  knots.forEach((b,i)=>{b.disabled=locked;b.setAttribute('aria-pressed',String(i===point));});
  for(const b of [offset.s,weight.s,width.s,preview,optimize,reset,restore,save,prior,undo])b.disabled=locked;
  compare.hidden=!previousCurve;
  prior.hidden=!images.prior;
  prior.textContent=mode==='prior'?'查看优化后':'查看优化前';
  prior.setAttribute('aria-pressed',String(mode==='prior'));
  if(curve){
   const limit=Math.floor(curve.limit_px*10)/10;
   offset.s.min=-limit;offset.s.max=limit;offset.s.value=curve.offset_px[point];
   weight.s.value=Math.round(100*curve.weights[point]);
   width.s.value=-curve.width;
  }
  for(const {s} of [offset,weight,width])
   s.style.setProperty('--fill',(100*(s.value-s.min)/(s.max-s.min))+'%');
  offset.out.textContent='点 '+(point+1)+' · 定位偏移 '+Number(curve?.offset_px[point]||0).toFixed(1)+' px';
  offset.out.className='jawPoint';
  weight.out.textContent='该点强度 '+weight.s.value+'%';
  width.out.textContent='名义收窄 '+width.s.value+'% · 单侧取一半';
  tip.textContent=mode==='edit'?'青线辅助定位。沿短线拖动，向内为正。':
   mode==='before'?'当前照片版本，尚未应用本次液化。':
   mode==='prior'?'正在查看优化前的液化效果。':
   mode==='motion'?'青色越浓位移越大。按住照片看调整前。':'按住照片看调整前，松开看效果。';
  info.textContent=summary;
  draw();
 }
 function invalidate(){
  delete images.after;delete images.motion;delete images.prior;previousCurve=null;mode='edit';
  summary='参数已调整，重新预览查看效果。';sync();
 }
 offset.s.oninput=()=>{curve.offset_px[point]=+offset.s.value;invalidate();};
 weight.s.oninput=()=>{curve.weights[point]=+weight.s.value/100;invalidate();};
 width.s.oninput=()=>{curve.width=-Number(width.s.value);invalidate();};
 function pos(e){
  const box=canvas.getBoundingClientRect();
  return [(e.clientX-box.left)*canvas.width/box.width,(e.clientY-box.top)*canvas.height/box.height];
 }
 canvas.onpointerdown=e=>{
  if(loading||!curve||e.button!==0||drag!==null)return;
  if(mode==='motion'||mode==='after'){
   canvas.setPointerCapture(e.pointerId);draw(true);return;
  }
  if(mode!=='edit')return;
  const [x,y]=pos(e);
  const distances=curve.offset_px.map((v,i)=>{const [a,b]=locationOf(i,v);return Math.hypot(x-a,y-b);});
  if(Math.min(...distances)>18*canvas.width/canvas.getBoundingClientRect().width)return;
  point=distances.indexOf(Math.min(...distances));drag=e.pointerId;canvas.setPointerCapture(drag);sync();
 };
 canvas.onpointermove=e=>{
  if(e.pointerId!==drag||loading||!curve)return;
  const [x,y]=pos(e),[a,b]=locationOf(point,0),[nx,ny]=curve.normals[point];
  const value=Math.round(((x-a)*nx+(y-b)*ny)*10)/10;
  curve.offset_px[point]=clamp(value,+offset.s.min,+offset.s.max);invalidate();
 };
 canvas.onlostpointercapture=()=>{drag=null;draw();};
 async function decode(data){
  const img=new Image();img.src='data:image/png;base64,'+data;await img.decode();return img;
 }
 async function run(draft,search=false){
  if(loading)return;
  loading=true;mode='edit';summary=draft?'定位下颌…':'正在核对保护区域和位移…';
  if(search)summary='正在试调曲线，比较固定位置的纹理与明暗交界…';
  if(draft){images={};curve=null;point=2;previousCurve=null;}
  else{delete images.after;delete images.motion;}
  sync();
  try{
   const data={id,revision,side:side.value,parser:'zoom6',width:-Number(width.s.value)};
   if(usage)data[usage.value]=selection;
   if(draft)data.draft=true;else data.curve=curve;
   if(search)data.optimize=true;
   const r=await request('agent-jaw',data);
   if(!root.isConnected)return;
   if(r.state==='unchanged'){summary='保留原图 · '+r.reason;return;}
   if(draft){
    const img=await decode(r.files.before);
    canvas.width=img.width;canvas.height=img.height;images.before=img;curve=r.curve;
    summary='仅预览，不写入照片。导出曲线可交给 Agent。';
   }else{
    const [after,motion,original]=await Promise.all([decode(r.files.after),decode(r.files.motion),
     r.files.prior?decode(r.files.prior):null]);
    images.after=after;images.motion=tintMotion(motion);
    mode='after';
    summary='峰值 '+r.report.geometry.max_motion_px.toFixed(2)+' px · 网格内移 '+r.report.mesh_inward+'/33 点。请检查发丝和下颌过渡。';
    if(search){
     const {trials,selected,improved}=r.optimization;
     const start=trials[0],best=trials[selected];
     if(improved){
      previousCurve=curve;curve=r.curve;images.prior=original;
      point=curve.offset_px.findIndex((v,i)=>v!==previousCurve.offset_px[i]);
     }
     const outcome=improved?(start.state==='review'?'固定位置内移 '+start.inward+' → '+best.inward+' 点':
      '找到可预览曲线，固定位置内移 '+best.inward+' 点'):'未见可靠改善，保留原曲线';
     const changes=improved?curve.offset_px.flatMap((v,i)=>v===previousCurve.offset_px[i]?[]:[i+1]):[];
     const adjusted=changes.length?'调整第 '+changes.join('、')+' 点。':'';
     summary='试算 '+trials.length+' 条 · '+adjusted+outcome+'。峰值 '+best.peak_px.toFixed(2)+' px。';
    }
   }
  }catch(err){summary=err.message;}
  finally{
   if(!images.after)delete images.prior;
   loading=false;sync();
  }
 }
 const drafts=new Map();
 let activeKey='';
 function loadSide(){
  if(curve)drafts.set(activeKey,curve);
  activeKey=side.value+':'+(usage?.value||'');
  run(true).then(()=>{
   const previous=drafts.get(activeKey);
   if(previous&&curve&&previous.base===curve.base){curve=previous;sync();}
  });
 }
 side.onchange=loadSide;if(usage)usage.onchange=loadSide;
 dialog('下颌曲线 · 局部预览',root);loadSide();
}
