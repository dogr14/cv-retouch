'use strict';
const projectPath=location.pathname.match(/^\/p\/[0-9a-f]{32}(?=\/)/)?.[0]||'';
const storageKey=key=>projectPath?projectPath+':'+key:key;
const $=id=>document.getElementById(id);
const all=s=>Array.from(document.querySelectorAll(s));
const icons={
 download:'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',
 split:'M9 4H3v16h6 M15 4h6v16h-6 M12 2v20',
 columns:'M3 4h18v16H3z M12 4v16',
 single:'M3 4h18v16H3z',
 eye:'M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
 expand:'M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6',
 arrows:'M9 7l-5 5 5 5 M15 7l5 5-5 5',
 fit:'M8 3H3v5 M16 3h5v5 M3 16v5h5 M16 21h5v-5 M7 7h10v10H7z',
 face:'M8 3H3v5 M16 3h5v5 M3 16v5h5 M16 21h5v-5 M8 9v2 M16 9v2 M8 15q4 4 8 0',
 minus:'M5 12h14',plus:'M5 12h14 M12 5v14',
 keys:'M2 5h20v14H2z M6 9h.5 M10 9h.5 M14 9h.5 M18 9h.5 M6 12h.5 M10 12h.5 M14 12h.5 M18 12h.5 M9 15h6',
 stack:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
 prev:'M15 5l-7 7 7 7',next:'M9 5l7 7-7 7',add:'M3 7h7l2 2h9v11H3z M3 7V4h7l2 3 M12 12v5 M9.5 14.5h5',
 tune:'M3 6h5m4 0h9 M3 12h11m4 0h3 M3 18h3m4 0h11 M8 4h4v4H8z M14 10h4v4h-4z M6 16h4v4H6z',
 reset:'M4 10a8.5 8.5 0 1 1 1 7 M4 4v6h6',
 copy:'M8 8h12v13H8z M4 16H3V3h12v2',
 save:'M4 3h13l4 4v14H4z M8 3v6h8V3 M8 21v-8h9v8',
 heart:'M12 21L4 13C-3 5 7 0 12 7C17 0 27 5 20 13Z',
 close:'M6 6l12 12M6 18L18 6'
};
all('[data-icon]').forEach(el=>{
 el.insertAdjacentHTML('afterbegin','<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[el.dataset.icon]+'"/></svg>');
 if(el.title)el.setAttribute('aria-label',el.title);
});
const axes={},baseKeys=[];
const group='mask';
let timer,rendering=false;
const baseOf=p=>Object.fromEntries(baseKeys.map(k=>[k,p[k]]));
const active='current';
const signature=p=>JSON.stringify(baseOf(p))+(versions?.mask||'');
const restore=(it,p)=>({...it.base,...p});

const canvas=$('photo'),ctx=canvas.getContext('2d',{alpha:false}),stage=$('stage');
let state={items:[],events:[]},item,versions,mode='single',assets,serial=0,ratio=.5;
let view='face',zoom=1,cx=0,cy=0,peeking=false,busy=false,toastTimer;
let resultPreview=null,photoView=null,previewSerial=0;
const clamp=(n,lo,hi)=>Math.min(hi,Math.max(lo,n));
function el(tag,text){const x=document.createElement(tag);x.textContent=text;return x;}
function toast(text,time=3200){
 clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;
 if(time)toastTimer=setTimeout(()=>$('toast').hidden=true,time);
}
function dialog(title,...rows){
 $('modalTitle').textContent=title;$('content').replaceChildren(...rows);$('modal').showModal();
}
$('close').onclick=()=>$('modal').close();
async function request(path,data,file){
 const opt=data||file?{method:'POST',headers:{'X-Desk':'1',...(file?{'X-Name':encodeURIComponent(file.name)}:{'Content-Type':'application/json'})},body:file||JSON.stringify(data)}:{};
 if(data?.action==='discard_proof')opt.keepalive=true;
 const r=await fetch(projectPath+'/api/'+path,opt),d=await r.json();
 if(!r.ok)throw Error(d.error||'请求失败');return d;
}
function initial(it){return {current:restore(it,it.params),mask:''};}
function winner(it){
 const event=state.events.findLast(e=>e.id===it.id);
 return event&&event.choice!=='undo'?event:null;
}
function stored(key,fallback=null){
 try{return JSON.parse(localStorage.getItem(storageKey(key)))??fallback;}catch{return fallback;}
}
function valid(p){return p&&Object.keys(axes).every(k=>Number.isInteger(p[k])&&p[k]>=0&&p[k]<=100);}
function recalled(it){

 const saved=stored('single:'+it.id);
 if(valid(saved?.current))return saved;
 const event=winner(it),key=event?.choice||'B',legacy=stored('pearl1:'+it.id);
 for(const source of [legacy,event]){
  if(source?.[key]){
   const current=restore(it,source[key]);
   if(valid(current))return {current,mask:source.mask||''};
  }
 }
 return initial(it);
}
function same(a,b){return Object.keys(axes).every(k=>a[k]===b[k]);}
function paintRange(input){input.style.setProperty('--fill',input.value+'%');}
function controls(registry){
 for(const [part,name] of Object.entries(registry.regions.parts))$('smartPart').add(new Option(name,part));
 for(const {key,label,group} of registry.controls){
  axes[key]=label;
  if(group==='base')baseKeys.push(key);
 }
}
const editor=createMaskEditor({previewing:()=>!!resultPreview});
const documents=createDocuments({showResult:previewResult,clear:clearPreview});
const explorer=createExplorer({previewing:()=>!!resultPreview});
function currentBase(v){
 const key=signature(versions[v]);
 if(!versions.mask&&key===signature(item.base))return assets;
 return assets.cache.get(key);
}
function pending(){return assets&&!assets.composite&&!currentBase(active)?[active]:[];}
let quickBusy=false;
function quickVersion(){
 return assets&&pending().find(v=>!currentBase(v)&&
  assets.fast[v]?.key!==signature(versions[v])&&assets.fastError!==signature(versions[v]));
}
async function quickPreview(){
 const v=quickVersion();
 if(!v||quickBusy)return;
 quickBusy=true;
 const owner=assets,key=signature(versions[v]),mask=versions.mask;
 try{
  const data=await request('quick',{id:item.id,base:baseOf(versions[v]),mask});
  if(owner!==assets||mask!==versions.mask||currentBase(v))return;
  const full=new Image();full.src='data:image/jpeg;base64,'+data.full;
  await full.decode();
  const result={key,full};
  if(data.delta){
   const img=new Image();img.src='data:image/png;base64,'+data.delta;await img.decode();
   const c=document.createElement('canvas');c.width=owner.raw.width;c.height=owner.raw.height;
   const context=c.getContext('2d');context.drawImage(img,0,0,c.width,c.height);
   const out=context.getImageData(0,0,c.width,c.height),d=out.data;
   owner.rawPixels??=pixels(owner.raw).data;
   const raw=owner.rawPixels;
   for(let i=0;i<d.length;i+=4){
    const use=raw[i+3]===255&&!owner.clipped?.[i>>2];
    for(let k=i;k<i+3;k++)d[k]=raw[k]+(use?d[k]-128:0);
    d[i+3]=raw[i+3];
   }
   result.original=out;result.crop=c;
   if(!item.detail)context.putImageData(out,0,0);
  }
  if(owner!==assets||mask!==versions.mask||currentBase(v))return;
  if(key!==signature(versions[v]))return;
  owner.fast[v]=result;
  $('pending').textContent='快速预览 · 等待原尺寸复核';
  draw();
 }catch{
  owner.fastError=key;
 }finally{
  quickBusy=false;
  if(quickVersion())requestAnimationFrame(quickPreview);
 }
}
function queuePreview(){
 if(resultPreview){
  $('export').disabled=$('import').disabled=true;
  return;
 }
 clearTimeout(timer);
 const wait=pending();
 $('pending').hidden=!wait.length;
 $('pending').disabled=true;
 $('pending').textContent=wait.some(v=>assets.fast[v]?.key===signature(versions[v]))?'快速预览 · 等待原尺寸复核':'正在更新肤质…';
 $('export').disabled=!assets||busy||editor.blocked()||!!assets?.newer||wait.includes(active);
 $('import').disabled=busy||editor.blocked();
 const history=$('photoHistory');
 history.hidden=!item||(!item.parent&&item.fine);
 $('refine').disabled=!assets||busy||editor.blocked();
 $('refine').textContent=item?.parent?'查看旧版记录':'重新打开精细版';
 if(wait.length&&!quickBusy)requestAnimationFrame(quickPreview);
 if(wait.length&&!rendering)timer=setTimeout(renderBase,500);
}
async function renderBase(){
 const v=pending()[0];
 if(!v||rendering)return;
 const owner=assets,key=signature(versions[v]);
 rendering=true;
 let failed=false;
 try{
  const data=await request('preview',{id:item.id,base:baseOf(versions[v]),mask:versions.mask});
  if(assets!==owner)return;
  const result={};
  for(const [name,bytes] of Object.entries(data)){
   const img=new Image();img.src='data:image/'+(name==='full'?'jpeg':'png')+';base64,'+bytes;
   await img.decode();result[name]=img;
  }
  if(assets!==owner||signature(versions.current)!==key)return;
  if(item.detail)result.original=pixels(result.crop);
  owner.cache.clear();
  owner.cache.set(key,result);
 }catch(e){
  if(assets===owner&&signature(versions[v])===key){
   failed=true;$('pending').disabled=false;$('pending').textContent='肤质预览失败 · 点击重试';toast(e.message);
  }
 }finally{
  rendering=false;
  if(!failed&&assets){queuePreview();editor.update();draw();}
 }
}
$('pending').onclick=queuePreview;
function previewChrome(){
 const on=!!resultPreview;
 document.body.classList.toggle('previewing',on);
 $('resultBar').hidden=!on;
 $('resultTitle').textContent=on?resultPreview.label:'';
 $('resultTitle').title=on?resultPreview.label:'';
 if(on){
  $('leftTag').hidden=$('rightTag').hidden=$('splitter').hidden=true;
  $('peek').disabled=true;
 }
}
async function previewResult(result){
 if(!result?.src)return;
 const token=++previewSerial;
 const previous=!resultPreview&&assets?{zoom,cx,cy,view}:null;
 try{
  const image=new Image();image.src=result.src;await image.decode();
  if(token!==previewSerial)return;
  if(!resultPreview&&previous)photoView=previous;
  const clean=v=>String(v||'').replace(/[\\/:*?"<>|\s]+/g,'-').replace(/^-+|-+$/g,'');
  const extension=/^data:image\/png/i.test(result.src)?'png':'jpg';
  const stem=clean((item?.name||'result').replace(/\.[^.]+$/,''));
  const tag=clean((result.alt||'result').replace(/\.(png|jpe?g)$/i,''));
  const run=result.run?clean(result.run.slice(0,6))+'-':'';
  resultPreview={image,src:result.src,alt:result.alt||'',
   filename:`${stem}-${run}${tag||'result'}.${extension}`,
   label:result.title||result.alt||'结果预览'};
  cx=(image.naturalWidth||image.width)/2;cy=(image.naturalHeight||image.height)/2;
  view='fit';zoom=minimum();
  sync();
 }catch(e){toast('无法显示结果图 · '+e.message);}
}
function clearPreview(){
 ++previewSerial;
 if(!resultPreview)return;
 resultPreview=null;
 if(photoView&&assets){zoom=photoView.zoom;cx=photoView.cx;cy=photoView.cy;view=photoView.view;}
 photoView=null;
 if(assets)sync();
 else{editor.update();previewChrome();draw();}
}
function sync(){
 editor.update();
 explorer.context();
 $('redevelop').hidden=item?.media?.format!=='RAW';
 $('redevelop').disabled=!assets||busy||!!resultPreview||editor.blocked();
 $('timeline').disabled=!assets||busy||editor.blocked()||!!resultPreview;
 $('timeline').textContent=assets?.newer?'载入 V'+assets.newer:'记录 · '+(assets?.pipeline?.revision??0);
 $('face').disabled=!item?.box||!!resultPreview;
 $('peek').disabled=!!resultPreview;
 $('leftTag').textContent='原图';
 $('rightTag').textContent='当前效果';
 $('rightTag').hidden=false;
 $('leftTag').hidden=$('splitter').hidden=mode==='single'||peeking||group==='mask'||!!resultPreview;
 $('rightTag').textContent=assets?.composite?'合成效果':'蒙版编辑';
 if(peeking)$('rightTag').textContent='原图';
 if(editor.agentImage())$('rightTag').textContent=peeking?'交接前':'局部效果';
 previewChrome();
 queuePreview();
 
 draw();
}
function invalidated(v){if(assets)delete assets.rendered[v];}

function pixels(img){
 const c=document.createElement('canvas');c.width=img.width;c.height=img.height;
 const context=c.getContext('2d');context.drawImage(img,0,0);
 return context.getImageData(0,0,c.width,c.height);
}
// Same native masks and channel equations as pearl_detail.mix, no extra inference.
function variant(v,base){
 if(!item.detail)return base.crop;
 if(assets.rendered[v])return assets.rendered[v];
 const p=versions[v],a=base.original.data,m=assets.m1.data,n=assets.m2.data;
 const c=document.createElement('canvas');c.width=assets.crop.width;c.height=assets.crop.height;
 const context=c.getContext('2d'),out=context.createImageData(c.width,c.height),d=out.data;
 const depth=p.depth*15/25500,blush=p.blush/25500,eye=p.under_eye*.43/25500,
 sparkle=p.shimmer*.8/25500,lip=p.lip_gloss*.54/25500;
 for(let i=0;i<a.length;i+=4){
  if(assets.clipped?.[i>>2]){d[i]=a[i];d[i+1]=a[i+1];d[i+2]=a[i+2];d[i+3]=a[i+3];continue;}
  const shade=m[i]*depth,pink=m[i+1]*blush,s=Math.min(1,m[i+2]*eye+n[i+1]*sparkle+n[i+2]*lip);
  d[i]=(a[i]-shade+3*pink)*(1-s)+255*s;
  d[i+1]=(a[i+1]-shade-9*pink)*(1-s)+247*s;
  d[i+2]=(a[i+2]-shade+pink)*(1-s)+255*s;d[i+3]=a[i+3];
 }
 context.putImageData(out,0,0);assets.rendered[v]=c;return c;
}
function frameSize(){
 const image=resultPreview?.image;
 return image?{width:image.naturalWidth||image.width,height:image.naturalHeight||image.height}:item;
}
function minimum(){
 const frame=frameSize();
 return frame?Math.min(stage.clientWidth/frame.width,stage.clientHeight/frame.height):1;
}
function zoomUi(){
 $('percent').textContent=Math.round(zoom*100)+'%';
 $('scale').value=Math.log(zoom/minimum())/Math.log(Math.max(3,minimum()*4)/minimum())*100;
 paintRange($('scale'));
 for(const k of ['face','fit'])$(k).classList.toggle('on',view===k);
}
function resetView(which){
 if(!assets&&!resultPreview)return;
 const frame=frameSize();
 if(!frame)return;
 view=which;
 if(!resultPreview&&which==='face'&&item.box){
  const [l,t,r,b]=item.box;cx=(l+r)/2;cy=(t+b)/2-(b-t)*.035;
  zoom=Math.min(stage.clientWidth/(r-l),stage.clientHeight/(b-t))*.94;
 }else{cx=frame.width/2;cy=frame.height/2;zoom=minimum();view='fit';}
 draw();
}
function draw(){
 if(!assets&&!resultPreview)return;
 const W=stage.clientWidth,H=stage.clientHeight;
 if(!W||!H)return;
 const dpr=window.devicePixelRatio||1;
 if(canvas.width!==Math.round(W*dpr)||canvas.height!==Math.round(H*dpr)){
  canvas.width=Math.round(W*dpr);canvas.height=Math.round(H*dpr);
 }
 zoom=clamp(zoom,minimum(),Math.max(3,minimum()*4));
 const clipCenter=(v,n,s)=>s>=n?n/2:clamp(v,s/2,n-s/2);
 if(resultPreview){
  const image=resultPreview.image,width=image.naturalWidth||image.width,height=image.naturalHeight||image.height;
  cx=clipCenter(cx,width,W/zoom);cy=clipCenter(cy,height,H/zoom);
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.fillStyle='#1e1e1e';ctx.fillRect(0,0,W,H);
  const x=W/2-cx*zoom,y=H/2-cy*zoom;
  ctx.imageSmoothingQuality='high';ctx.drawImage(image,x,y,width*zoom,height*zoom);
  zoomUi();return;
 }
 cx=clipCenter(cx,item.width,W/zoom);cy=clipCenter(cy,item.height,H/zoom);
 ctx.setTransform(dpr,0,0,dpr,0,0);ctx.fillStyle='#1e1e1e';ctx.fillRect(0,0,W,H);
 const x=W/2-cx*zoom,y=H/2-cy*zoom;
 function layer(v){
  const raw=v==='raw';
  const base=raw?assets:currentBase(v)||assets.fast[v]||assets.last[v]||assets;
  if(!raw&&assets.last[v]!==base){assets.last[v]=base;invalidated(v);}
  ctx.drawImage(raw?assets.fullRaw:base.full,x,y,item.width*zoom,item.height*zoom);
  if(item.box){
   const [l,t,r,b]=item.box;
   const X=x+l*zoom,Y=y+t*zoom,w=(r-l)*zoom,h=(b-t)*zoom;
   // Keep partial edge pixels out of the composite, including at fractional zoom.
   const dx=Math.ceil(X*dpr)+1,dy=Math.ceil(Y*dpr)+1;
   ctx.save();ctx.beginPath();
   ctx.rect(dx/dpr,dy/dpr,(Math.floor((X+w)*dpr)-dx-1)/dpr,(Math.floor((Y+h)*dpr)-dy-1)/dpr);
   ctx.clip();ctx.fillStyle='#696a6e';ctx.fillRect(X,Y,w,h);
   ctx.imageSmoothingQuality='high';ctx.drawImage(raw?assets.raw:variant(v,base),X,Y,w,h);ctx.restore();
  }
 }
 const localFrame=editor.agentImage();
 if(localFrame)ctx.drawImage(localFrame,x,y,item.width*zoom,item.height*zoom);
 else{
  if(!peeking&&assets.composite)ctx.drawImage(assets.composite,x,y,item.width*zoom,item.height*zoom);
  else layer(peeking?'raw':active);
  editor.paint(x,y,item.width*zoom,item.height*zoom);
 }
 if(!peeking&&mode!=='single'&&group!=='mask'){
  ctx.save();ctx.beginPath();ctx.rect(0,0,W*ratio,H);ctx.clip();layer('raw');ctx.restore();
 }
 zoomUi();
}
function changeZoom(z,x=stage.clientWidth/2,y=stage.clientHeight/2){
 if(!assets&&!resultPreview)return;
 z=clamp(z,minimum(),Math.max(3,minimum()*4));
 cx+=(x-stage.clientWidth/2)*(1/zoom-1/z);
 cy+=(y-stage.clientHeight/2)*(1/zoom-1/z);
 zoom=z;view='free';draw();
}
function split(n){
 ratio=clamp(n,.02,.98);$('splitter').style.left=ratio*100+'%';
 $('splitter').setAttribute('aria-valuenow',Math.round(ratio*100));draw();
}
let drag=null;
stage.onpointerdown=e=>{
 if(e.target.closest('#resultBar'))return;
 if((!assets&&!resultPreview)||e.button!==0)return;
 drag={line:!!e.target.closest('#splitter')&&!resultPreview,x:e.clientX,y:e.clientY,cx,cy};
 stage.setPointerCapture(e.pointerId);stage.classList.add('drag');
};
stage.onpointermove=e=>{
 if(!drag||(!assets&&!resultPreview))return;
 if(drag.line)split((e.clientX-stage.getBoundingClientRect().left)/stage.clientWidth);
 else{view='free';cx=drag.cx-(e.clientX-drag.x)/zoom;cy=drag.cy-(e.clientY-drag.y)/zoom;draw();}
};
stage.onlostpointercapture=()=>{drag=null;stage.classList.remove('drag');};
stage.ondblclick=e=>{
 if(resultPreview)resetView('fit');
 else if(!e.target.closest('#splitter'))resetView(view==='face'?'fit':'face');
 else split(.5);
};
stage.onwheel=e=>{e.preventDefault();const b=stage.getBoundingClientRect();changeZoom(zoom*Math.exp(-e.deltaY*.0015),e.clientX-b.left,e.clientY-b.top);};
$('splitter').onkeydown=e=>{if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();e.stopPropagation();split(ratio+(e.key==='ArrowRight'?.04:-.04));}};
$('scale').oninput=()=>{if(assets||resultPreview)changeZoom(minimum()*Math.pow(Math.max(3,minimum()*4)/minimum(),+$('scale').value/100));};
$('more').onclick=()=>changeZoom(zoom*1.25);$('less').onclick=()=>changeZoom(zoom/1.25);
$('percent').onclick=()=>changeZoom(1);
$('fit').onclick=()=>resetView('fit');$('face').onclick=()=>resetView('face');
new ResizeObserver(()=>view==='free'?draw():resetView(view)).observe(stage);
function photoList(){
 const fine=new Map(state.items.filter(it=>it.parent&&it.fine).map(it=>[it.parent,it]));
 return state.items.filter(it=>!it.parent).map(it=>fine.get(it.id)||it);
}
function photoIndex(photos){
 return photos.findIndex(it=>(it.parent||it.id)===(item?.parent||item?.id));
}
let refining=false;
async function openPhoto(source){
 if(!source||refining||!editor.canLeave())return;
 const target=source.fine?source:state.items.find(it=>it.parent===source.id&&it.fine);
 if(target)return select(target);
 const wasBusy=busy;
 refining=true;setBusy(true);
 toast('首次打开旧照片，正在计算精细蒙版…',0);
 try{
  const result=await request('refine',{id:source.id});
  if(!result.item?.fine)throw Error('未生成精细蒙版');
  if(!state.items.some(it=>it.id===result.id))state.items.push(result.item);
  $('toast').hidden=true;
  await select(result.item);
 }catch(e){
  await select(source);
  toast('精细分割失败，已打开旧版，可在版本记录中重试 · '+e.message,9000);
 }finally{refining=false;setBusy(wasBusy);}
}
function film(){
 explorer.refresh();
 const list=$('film');list.replaceChildren();
 const photos=photoList(),i=photoIndex(photos);
 $('number').textContent=String(i+1).padStart(2,'0')+' / '+String(photos.length).padStart(2,'0');
 photos.forEach((it,index)=>{
  const b=el('button',''),img=new Image();img.src=projectPath+'/image/'+it.id+'/thumb.jpg';img.alt=it.name;
  b.title=it.name;b.className='tile'+(index===i?' active':'');b.onclick=()=>openPhoto(it);
  b.append(img,el('em',String(index+1).padStart(2,'0')));
  list.append(b);
 });
 $('prev').disabled=i<=0;$('next').disabled=i>=photos.length-1;
 list.querySelector('.active')?.scrollIntoView({block:'nearest',inline:'nearest'});
}
async function select(it,clean=false){
 if(!it||!editor.canLeave())return;
 clearPreview();
 documents.photo(it.name);
 document.body.classList.remove('emptyProject');
 const current=++serial;item=it;assets=null;versions=clean?initial(it):recalled(it);

 $('filename').title=it.media?[it.media.format,it.media.bit_depth+' 位',it.media.camera?.Model,it.media.develop_sha256?'已显影':'',...it.media.warnings].filter(Boolean).join(' · '):it.name;
 $('filename').textContent=it.name;$('size').textContent=it.width+' × '+it.height+'  ·  '+it.name.split('.').pop().toUpperCase();
 $('loading').textContent='正在载入照片…';$('loading').hidden=false;film();sync();
 try{
  const sources={fullRaw:'original.jpg',full:'base.jpg'};
  if(it.box)Object.assign(sources,{raw:'raw.png',crop:'crop.png'});
  if(it.detail)Object.assign(sources,{mask1:'mask1.png',mask2:'mask2.png'});
  const loaded={rendered:{},cache:new Map(),last:{},fast:{}};
  await Promise.all(Object.entries(sources).map(async ([key,f])=>{
   const img=new Image();img.src=projectPath+'/image/'+it.id+'/'+f;await img.decode();loaded[key]=img;
  }));
  if(current!==serial)return;
  if(it.detail){
   loaded.m1=pixels(loaded.mask1);loaded.m2=pixels(loaded.mask2);loaded.original=pixels(loaded.crop);
   delete loaded.mask1;delete loaded.mask2;
  }
  const legacy=clean?[]:stored('local-stack:'+it.id,[]);
  const flow=await request('pipeline',{id:it.id,action:'open',params:versions.current,mask:versions.mask||'',legacy});
  if(current!==serial)return;
  versions={current:flow.params,mask:flow.mask};
  loaded.pipeline=flow;
  await editor.load(it,versions.mask,loaded);
  if(flow.layers.some(l=>l.enabled)){
   const data=await request('pipeline',{id:it.id,action:'compose',revision:flow.revision});
   loaded.composite=await editor.decodeAgent(data);
  }
  if(current!==serial)return;
  try{localStorage.setItem(storageKey('lastPhoto'),JSON.stringify(it.id));}catch{}
  assets=loaded;editor.reset();$('loading').hidden=true;resetView('face');split(.5);sync();
  await editor.openResource({type:'blank'});

 }catch(e){
  if(current!==serial)return;
  const message=el('span','无法打开照片 · '+e.message);
  $('loading').replaceChildren(message);
  if(!clean&&(stored('single:'+it.id)||stored('local-stack:'+it.id)?.length)){
   const retry=el('button','跳过旧浏览器草稿打开 · 保留旧数据');
   retry.onclick=()=>select(it,true);$('loading').append(retry);
  }
 }
}
$('prev').onclick=()=>{const rows=photoList();return openPhoto(rows[photoIndex(rows)-1]);};
$('next').onclick=()=>{const rows=photoList();return openPhoto(rows[photoIndex(rows)+1]);};
all('[data-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.mode;sync();});
function peek(on){if(!assets||resultPreview||on===peeking)return;peeking=on;sync();}
$('peek').onpointerdown=e=>{e.currentTarget.setPointerCapture(e.pointerId);peek(true);};
$('peek').onlostpointercapture=()=>peek(false);window.onblur=()=>peek(false);
$('backToPhoto').onclick=()=>clearPreview();
$('exportResult').onclick=()=>{
 if(!resultPreview)return;
 saveLink(resultPreview.src,resultPreview.filename).click();
 toast('已导出 '+resultPreview.filename);
};
$('expand').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch{toast('此浏览器不支持全屏');}};
function saveLink(url,name){
 const a=el('a',name);a.download=name;a.href=url;return a;
}
$('timeline').onclick=()=>{
 if(assets?.newer&&editor.canLeave())return select(item);
 return editor.timeline();
};
let checking=false;
async function checkForUpdates(){
 if(checking||!assets||busy||editor.blocked()||document.hidden||$('modal').open)return;
 const owner=assets;
 checking=true;
 try{
  const next=await request('pipeline/'+item.id);
  if(owner===assets&&next.revision>assets.pipeline.revision&&!editor.blocked()&&assets.newer!==next.revision){
   assets.newer=next.revision;sync();
   toast('工程中有新处理结果，点击右侧「载入 V'+next.revision+'」查看。',6000);
  }
 }catch{/* Keep unsaved selection work intact during reconnects. */}
 finally{checking=false;}
}
setInterval(checkForUpdates,5000);
window.addEventListener('focus',checkForUpdates);
$('help').onclick=()=>{
 const rows=Object.entries({'上一张 / 下一张':'← / →','撤销 / 重做':'Ctrl+Z / Ctrl+Y','按住查看原图':'空格','切换全图与面部':'双击画面','放大或缩小':'滚轮','平移':'拖动画面','全屏':'F'}).map(([a,b])=>{
  const r=el('div','');r.className='row';r.append(el('span',a),el('strong',b));return r;
 });
 dialog('快捷键',...rows);
};
window.onkeydown=e=>{
 if($('portraitDesk').open||$('ptDelivery').open)return;
 if(e.target.closest('#docPane,.docStrip')||e.target.tagName==='TEXTAREA')return;
 if(!$('modal').open&&(e.ctrlKey||e.metaKey)&&!e.altKey&&
    (e.target.tagName!=='INPUT'||e.target.type==='range')&&['KeyZ','KeyY'].includes(e.code)){
  e.preventDefault();const back=e.code==='KeyZ'&&!e.shiftKey;
  $(back?'backStroke':'forwardStroke').click();return;
 }
 if($('modal').open||e.target.closest('#fileList')||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey)return;
 if(e.code==='Space'){e.preventDefault();peek(true);return;}
 if(e.repeat)return;
 if(e.key==='ArrowRight')$('next').click();
 if(e.key==='ArrowLeft')$('prev').click();
 if(e.code==='KeyF')$('expand').click();
};
window.onkeyup=e=>{if(e.code==='Space')peek(false);};
function setBusy(on){busy=on;sync();}
$('refine').onclick=()=>{
 if(item.parent)return select(state.items.find(it=>it.id===item.parent));
 return openPhoto(item);
};
function ioField(panel,label,values,initial){
 const row=el('label',label),input=el(Array.isArray(values)?'select':'input','');
 if(Array.isArray(values))for(const value of values)input.add(new Option(value,value));
 else input.type=values;
 if(values==='checkbox')input.checked=!!initial;
 else if(initial!=null)input.value=initial;
 row.append(input);panel.append(row);return input;
}
function developDialog(result){
 return new Promise(resolve=>{
  const modal=$('modal'),pane=el('div',''),left=el('div',''),right=el('div',''),img=el('img',''),note=el('small','');
  const reset=el('button','复位'),defaults=el('button','使用默认值导入'),apply=el('button','应用显影并导入');
  const buttons=el('div',''),error=el('small',''),draft=result.draft;
  let d,seq=0,timer,done=false,committing=false;
  pane.className='ioDevelop';right.className='ioPanel';buttons.className='ioButtons';apply.className='primary';
  left.append(img,note);pane.append(left,right);buttons.append(reset,defaults,apply);
  if(result.redevelop){
   left.append(el('p','另存为独立显影版本，重新计算基础层与蒙版。当前版本的图层和成片会保留，不会复制到新版本。'));
   apply.textContent='创建显影版本';reset.textContent='恢复当前参数';defaults.hidden=true;
  }
  function paint(data){
   img.src='data:image/jpeg;base64,'+data.preview;
   note.textContent='高光剪切 '+data.clipped+'% · '+[...new Set([...Object.values(result.meta.camera),result.meta.lens].filter(Boolean))].join(' / ');
  }
  function schedule(){
   clearTimeout(timer);const id=++seq;apply.disabled=defaults.disabled=true;
   timer=setTimeout(async()=>{
    try{
     const view=await request('develop/preview',{draft,develop:d});
     if(id===seq){paint(view);error.textContent='';apply.disabled=false;}
    }catch(e){if(id===seq)error.textContent=e.message;}
    finally{if(id===seq)defaults.disabled=false;}
   },220);
  }
  reset.onclick=()=>{
   clearTimeout(timer);seq++;d=structuredClone(result.develop);right.replaceChildren();paint(result);
   apply.disabled=defaults.disabled=false;error.textContent='';
   const mode=ioField(right,'白平衡',['as_shot','daylight','custom'],d.wb.mode);
   const profile=ioField(right,'显影风格',['standard','linear'],d.profile);
   mode.onchange=()=>{d.wb.mode=mode.value;schedule();};
   profile.onchange=()=>{d.profile=profile.value;schedule();};
   const labels={temp:'相对色温',tint:'相对色调',exposure:'曝光 EV',highlights:'高光恢复',shadows:'阴影',contrast:'对比度',saturation:'饱和度',whites:'白色色阶',blacks:'黑色色阶',vibrance:'自然饱和度'};
   for(const [k,[min,max]] of Object.entries(state.registry.io.ranges)){
    const group=k in d.wb?d.wb:d.tone;
    const slider=ioField(right,labels[k],'range',group[k]),value=el('output',group[k]);
    Object.assign(slider,{min,max,step:k==='exposure'?0.1:1,value:group[k]});
    slider.style.setProperty('--fill',100*(group[k]-min)/(max-min)+'%');slider.before(value);
    slider.oninput=()=>{
     group[k]=+slider.value;value.value=slider.value;
     if(group===d.wb)mode.value=d.wb.mode='custom';
     slider.style.setProperty('--fill',100*(group[k]-min)/(max-min)+'%');schedule();
    };
   }
  };
  const prevent=e=>{if(committing)e.preventDefault();};
  modal.addEventListener('cancel',prevent);
  modal.addEventListener('close',async()=>{
   clearTimeout(timer);seq++;modal.removeEventListener('cancel',prevent);
   if(!done){await request('develop/cancel',{draft}).catch(()=>{});resolve(null);}
  },{once:true});
  async function commit(develop){
   committing=true;error.textContent='正在显影并建立基础层…';
   const controls=[...pane.querySelectorAll('input,select'),reset,defaults,apply,$('close')];
   controls.forEach(x=>x.disabled=true);
   try{
    const data=await request('develop/commit',{draft,develop});
    done=true;modal.close();resolve(data);
   }catch(e){error.textContent=e.message;}
   finally{committing=false;controls.forEach(x=>x.disabled=false);}
  }
  defaults.onclick=()=>commit(result.develop);apply.onclick=()=>commit(d);
  reset.onclick();dialog(result.redevelop?'重新显影 · 新版本':'RAW 显影',pane,error,buttons);
 });
}
function showDeliveryProof(pane,data,cut=50){
 const {images,gamut,working_profile:working,display_profile:display,spec}=data;
 const [width,height]=data.master_dimensions;
 const header=el('div',''),stage=el('div',''),frame=el('div',''),slider=el('input',''),marks=el('div','');
 const line=el('div',''),master=el('img',''),output=el('img',''),overlay=el('img','');
 const png=bytes=>'data:image/png;base64,'+bytes;
 header.className='proofLabels';stage.className='proofStage';frame.className='proofFrame';
 marks.className='proofMarks';line.className='proofDivider';overlay.className='proofMask';
 master.alt='精修母版';output.alt='编码后成片';overlay.alt='ICC 往返偏差标记';
 header.append(el('strong','母版 · '+working),el('strong','成片 · '+spec.color.profile));
 master.src=png(images.master);output.src=png(images.output);overlay.hidden=true;
 frame.style.aspectRatio=width+'/'+height;frame.style.setProperty('--aspect',width/height);
 frame.append(master,output,overlay,line);stage.append(frame);
 slider.type='range';slider.min=0;slider.max=100;slider.value=cut;
 slider.setAttribute('aria-label','母版与成片分界');
 slider.oninput=()=>{
  frame.style.setProperty('--cut',slider.value+'%');
  line.hidden=slider.value==='0'||slider.value==='100';
  slider.setAttribute('aria-valuetext','母版 '+slider.value+'%，成片 '+(100-slider.value)+'%');
 };
 slider.oninput();
 function drag(e){
  const bounds=frame.getBoundingClientRect();
  slider.value=clamp(Math.round((e.clientX-bounds.left)*100/bounds.width),0,100);
  slider.oninput();
 }
 frame.onpointerdown=e=>{frame.setPointerCapture(e.pointerId);drag(e);};
 frame.onpointermove=e=>{if(frame.hasPointerCapture(e.pointerId))drag(e);};
 const count=n=>n==null?'不可用':!gamut.samples?'无可见采样':(n===0?'0%':n/gamut.samples<.0001?'<0.01%':(100*n/gamut.samples).toFixed(2)+'%');
 const choices=[
  ['不标记',null],
  ['输出偏差 '+count(gamut.output_changed),images.output_mask],
  ['显示偏差 '+count(gamut.display_changed),images.display_mask]
 ];
 for(const [label,mask] of choices){
  const button=el('button',label);
  button.disabled=label!=='不标记'&&!mask;
  button.setAttribute('aria-pressed',String(!marks.childElementCount));
  button.onclick=()=>{
   for(const option of marks.children)option.setAttribute('aria-pressed',String(option===button));
   overlay.hidden=!mask;
   if(mask)overlay.src=png(mask);
   else overlay.removeAttribute('src');
  };
  marks.append(button);
 }
 const size=data.bytes>=1048576?(data.bytes/1048576).toFixed(2)+' MiB':(data.bytes/1024).toFixed(1)+' KiB';
 const summary=[spec.format.toUpperCase()+' '+spec.bit_depth+' 位',data.dimensions.join(' × '),size,display+' 预览'];
 const info=el('small','拖动分界线对比。粉色标出母版经所选 ICC 往返后，通道偏差超过 1 个 8 位色阶的采样位置，共采样 '+gamut.samples.toLocaleString()+' 点。');
 pane.replaceChildren(header,stage,slider,el('div',summary.join('  ·  ')),marks,info,...data.warnings.map(w=>el('small',w)));
 pane.hidden=false;
}
$('export').onclick=()=>{
 if(!assets||busy)return;
 const io=state.registry.io,id=item.id,revision=assets.pipeline.revision;
 const panel=el('fieldset',''),fields=el('div',''),error=el('small',''),submit=el('button','导出');
 const layout=el('div',''),pane=el('section',''),proof=el('button','预览成片'),modal=$('modal');
 layout.className='deliveryLayout';pane.className='deliveryProof';pane.hidden=true;
 pane.setAttribute('aria-label','导出前打样');error.setAttribute('role','status');
 layout.append(pane,panel);proof.className='proofButton';
 panel.className=fields.className='ioPanel';submit.className='primary';
 const preset=ioField(panel,'成片预设',Object.keys(io.presets));
 panel.append(fields);
 const p3=matchMedia('(color-gamut: p3)').matches;
 const screen=ioField(panel,'打样显示色域',io.proof.displays,p3?'Display P3':'sRGB');
 const hint=el('small',''),ready=el('small','');
 ready.className='proofReady';ready.hidden=true;
 panel.append(hint,proof,ready);
 let ticket=null,expiry;
 function screenHint(){
  hint.textContent=screen.value==='Display P3'&&!p3?'浏览器未报告 P3 支持，屏幕可能无法呈现全部颜色。':'打样将临时保存，确认导出时可复用已编码的成片。';
 }
 function discard(token){
  if(token)request('pipeline',{id,action:'discard_proof',proof_token:token}).catch(()=>{});
 }
 function release(){
  clearTimeout(expiry);
  discard(ticket);ticket=null;
  ready.hidden=true;submit.textContent='导出';
 }
 function invalidate(){
  const hadProof=!pane.hidden;
  release();pane.hidden=true;pane.replaceChildren();proof.textContent='预览成片';
  if(hadProof)error.textContent='设置已更改，请重新预览。';
 }
 function prepared(data){
  clearTimeout(expiry);
  ticket=data.proof_token;
  if(!ticket)return;
  const until=new Date(Date.now()+data.expires_in*1000).toLocaleTimeString('zh-CN',{hour12:false});
  ready.textContent='已打样 · '+until+' 前可直接导出。关闭窗口或修改成片设置会清除暂存。';
  ready.hidden=false;submit.textContent='导出已打样成片';
  expiry=setTimeout(()=>{
   invalidate();error.textContent='打样已到期。可重新预览或按当前设置导出。';
  },data.expires_in*1000);
 }
 screen.onchange=()=>{screenHint();if(ticket)proof.click();};screenHint();
 for(const event of ['input','change'])panel.addEventListener(event,e=>{if(e.target!==screen)invalidate();});
 window.addEventListener('pagehide',invalidate);
 modal.addEventListener('close',()=>{
  window.removeEventListener('pagehide',invalidate);invalidate();
 },{once:true});
 preset.onchange=()=>{
  fields.replaceChildren();error.textContent='';
  const spec=structuredClone(io.presets[preset.value]),fmt=spec.format,cap=io.formats[fmt];
  const filename=ioField(fields,'文件名','text','export'+cap.ext[0]);
  const depth=ioField(fields,'成片位深',cap.depths.map(n=>n+' 位'),(spec.bit_depth||8)+' 位');
  depth.disabled=cap.depths.length===1;
  const depthNote=el('small','');fields.append(depthNote);
  const options={},labels={layered:'含未精修原图层',quality:'质量',subsampling:'子采样',optimize:'优化',progressive:'渐进式',method:'压缩方法',speed:'编码速度',compression:'压缩',compress_level:'压缩级别',lossless:'无损（回读验证）'};
  for(const [k,rule] of Object.entries(cap.options)){
   const numeric=typeof rule[0]==='number';
   const input=ioField(fields,labels[k],numeric?'number':rule==='bool'?'checkbox':rule,spec.options?.[k]);
   if(numeric){input.min=rule[0];input.max=rule[1];}
   options[k]=input;
  }
  const working=ioField(fields,'工作色域',io.working_profiles,'sRGB');
  const profile=ioField(fields,'输出 ICC',io.profiles,'sRGB');
  const intents={relative:'相对色度',perceptual:'感知',saturation:'饱和度',absolute:'绝对色度'};
  const intent=ioField(fields,'转换意图',io.intents.map(k=>intents[k]),intents.relative);
  const bpc=ioField(fields,'黑点补偿','checkbox',true);
  let followWorking=true;
  const mode=ioField(fields,'缩放方式',['原尺寸','长边','百分比','宽高范围'],spec.resize?'长边':'原尺寸');
  const width=ioField(fields,'长边 / 百分比 / 宽','number',2048),height=ioField(fields,'高','number',2048);
  mode.onchange=()=>{
   width.parentNode.hidden=!mode.selectedIndex;height.parentNode.hidden=mode.selectedIndex!==3;
   width.value=mode.selectedIndex===2?80:2048;
  };mode.onchange();
  const exif=ioField(fields,'EXIF',['仅拍摄信息','不保留','全部安全字段']);
  const xmp=ioField(fields,'保留 XMP（可能含位置）','checkbox');
  const iptc=cap.iptc&&ioField(fields,'保留 IPTC','checkbox');
  const dpi=cap.dpi&&ioField(fields,'DPI（留空沿用）','number');
  const matte=fmt==='jpeg'&&ioField(fields,'透明垫底色','color','#ffffff');
  function precisionNote(){
   const high=depth.selectedIndex>0;
   const lossless=fmt==='avif'&&options.lossless.checked;
   const nativeAVIF=fmt==='avif'&&(high||lossless);
   if(fmt==='avif'){
    options.quality.disabled=options.subsampling.disabled=lossless;
   }
   exif.disabled=xmp.disabled=nativeAVIF;
   working.parentNode.hidden=!high;
   const space=high?working.value:'sRGB';
   if(followWorking)profile.value=space;
   intent.parentNode.hidden=bpc.parentNode.hidden=profile.value===space;
   const messages=[];
   if(high){
    messages.push('从原片按 16 位重新精修，同时保留全尺寸 16 位 PNG 母版。');
    if(space!=='sRGB')messages.push('审片和兼容图使用 sRGB，母版保留 '+space+'。');
    if(profile.value==='sRGB'&&space!=='sRGB')messages.push('超出 sRGB 的颜色在成片中可能发生变化。');
    if(item.media?.bit_depth===8&&item.media.format!=='RAW')messages.push('8 位原片已丢失的细节无法恢复。');
   }
   if(options.layered?.checked)messages.push('将保留隐藏的未精修 Original 图层和可见的 Retouched 图层，分享前请确认。');
   if(nativeAVIF)messages.push('该模式仅嵌入 ICC，省略 EXIF 和 XMP。');
   if(fmt==='avif'&&lossless)messages.push('无损使用 4:4:4，质量 100，按所选位深校验。');
   if(fmt==='avif'&&!lossless&&!high)messages.push('有损 AVIF 可能改变透明度。');
   depthNote.textContent=messages.join(' ');depthNote.hidden=!messages.length;
  }
  depth.onchange=working.onchange=precisionNote;
  profile.onchange=()=>{followWorking=profile.value===(depth.selectedIndex?working.value:'sRGB');precisionNote();};
  if(options.layered)options.layered.onchange=precisionNote;
  if(fmt==='avif')options.lossless.onchange=precisionNote;
  precisionNote();
  async function deliver(isProof){
   const resize={mode:['none','long_edge','percent','width_height'][mode.selectedIndex]};
   if(mode.selectedIndex===3)Object.assign(resize,{width:+width.value,height:+height.value});
   else if(mode.selectedIndex)resize[resize.mode]=+width.value;
   spec.options=Object.fromEntries(Object.entries(options).map(([k,x])=>[k,x.type==='checkbox'?x.checked:x.type==='number'?+x.value:x.value]));
   spec.bit_depth=cap.depths[depth.selectedIndex];
   if(fmt==='avif'&&spec.options.lossless)Object.assign(spec.options,{quality:100,subsampling:'4:4:4'});
   spec.color={profile:profile.value};
   if(spec.bit_depth>8)spec.color.working_profile=working.value;
   if(!intent.parentNode.hidden)Object.assign(spec.color,{intent:io.intents[intent.selectedIndex],bpc:bpc.checked});
   spec.resize=resize;spec.filename=filename.value;
   spec.metadata={exif:exif.disabled?'none':['camera','none','all'][exif.selectedIndex],xmp:!xmp.disabled&&xmp.checked,iptc:!!iptc.checked};
   if(dpi.value)spec.metadata.dpi=+dpi.value;
   if(matte)spec.matte=matte.value;
   submit.disabled=panel.disabled=true;setBusy(true);
   const token=ticket,cut=pane.querySelector('input[type=range]')?.value;
   error.textContent=token?(isProof?'正在校验打样并更新预览…':'正在校验并导出已打样成片…'):
    (isProof?'正在按原尺寸精修、编码并回读…':'正在导出并校验…');
   try{
    if(isProof){
     const data=await request('pipeline',{id,action:'proof',revision,spec,display_profile:screen.value,
      ...(token?{proof_token:token}:{retain:true})});
     if(!modal.open||!layout.isConnected){discard(data.proof_token);return;}
     prepared(data);showDeliveryProof(pane,data,cut);
     error.textContent='';proof.textContent='刷新预览';modal.scrollTop=0;
     return;
    }
    const data=await request('pipeline',{id,action:'export',revision,spec,...(token?{proof_token:token}:{})});
    ticket=null;clearTimeout(expiry);
    explorer.refresh();
    if(!modal.open||!layout.isConnected)return;
    const summary=[data.spec.format.toUpperCase(),data.spec.bit_depth+' 位',data.spec.color.profile];
    const notes=[...data.warnings];
    if(data.reused_proof)summary.push("已复用打样成片");
    if(data.gamut){
     const {samples,srgb_changed}=data.gamut;
     const space=data.spec.color.working_profile;
     summary.push('母版 '+space);
     if(srgb_changed)notes.push('母版转到 sRGB 再转回后，'+srgb_changed+' / '+samples+' 个抽样像素的通道偏差超过 1 个 8 位色阶。');
    }
    dialog('导出完成',el('strong',summary.join(' · ')),el('small',data.outputs[0].path),...notes.map(w=>el('small',w)),
     ...data.outputs.map(o=>saveLink(o.url,o.name)));
   }catch(e){if(ticket)invalidate();error.textContent=e.message;}
   finally{setBusy(false);submit.disabled=panel.disabled=false;}
  }
  proof.onclick=()=>deliver(true);
  submit.onclick=()=>deliver(false);
 };
 preset.onchange();dialog('导出成片',layout,error,submit);
};
$('redevelop').onclick=async()=>{
 if(!item||busy||!editor.canLeave())return;
 setBusy(true);toast('正在读取显影参数…',0);
 try{
  const draft=await request('develop/reopen',{id:item.id});
  $('toast').hidden=true;
  const result=await developDialog(draft);
  if(result){
   state=result.state;await openPhoto(state.items.find(it=>it.id===result.id));
   toast('已保留原版本并打开新显影');
  }
 }catch(e){toast(e.message,8000);}
 finally{setBusy(false);}
};
$('import').onclick=()=>$('picker').click();
$('portraitPicker').onchange=$('packagePicker').onchange=$('picker').onchange=async event=>{
 const input=event.target,files=Array.from(input.files);input.value='';
 const portrait=input.id==='portraitPicker';
 if(!files.length||busy||!editor.canLeave())return;
 setBusy(true);let errors=[];
 for(const [i,f] of files.entries()){
  toast('正在处理 '+(i+1)+' / '+files.length+' · '+f.name,0);
  try{
   const pack=/\.cvproj$/i.test(f.name);
   if(f.size>(pack?2048:state.registry.io.limits.bytes/1048576)*1024*1024)throw Error(pack?'工程包超过 2 GiB':'文件超过 256 MiB');
   let result=await request(pack?'package':portrait?'portrait/import':'import',null,f);
   if(result.draft){
    $('toast').hidden=true;
    result=await developDialog(result);
    if(!result)continue;
   }
   state=result.state;await openPhoto(state.items.find(it=>it.id===result.id));
  }catch(e){errors.push(f.name+' · '+e.message);}
 }
 setBusy(false);toast(errors.length?errors.join(' / '):'照片已就绪',errors.length?9000:2500);
 if(portrait&&item&&errors.length<files.length)$('portraitOpen').click();
};
function emptyPhotos(){
 ++serial;clearPreview();item=null;assets=null;versions=null;
 documents.photo('照片');canvas.width=canvas.width;
 document.body.classList.add('emptyProject');film();
 const panel=el('div',''),add=el('button','导入第一张照片');panel.className='emptyStart';
 add.className='primary';add.onclick=()=>$('import').click();
 panel.append(el('strong',state.project.name),el('small','照片、蒙版和预设会保存在这个工程中'),add);
 if(state.trash?.length){
  const restore=el('button','打开回收站');restore.onclick=explorer.showTrash;panel.append(restore);
 }
 $('loading').hidden=false;$('loading').replaceChildren(panel);$('filename').textContent='暂无照片';
 $('size').textContent='';sync();
}
(async()=>{
 try{
  state=await request('state');
  $('projects').disabled=false;$('projectName').textContent=state.project.name;
  $('projects').title=state.project.name+' · 新建或打开工程';
  document.title='镜序 · 人像精修';

  $('picker').accept=[...state.registry.io.imports,'.cvproj'].join(',');
  controls(state.registry);
  const last=stored('lastPhoto');
  if(state.items.length)await openPhoto(state.items.find(it=>it.id===last)||state.items[0]);
  else emptyPhotos();
 }catch(e){$('loading').textContent='无法连接本地服务，请重新启动审片台';}
})();
