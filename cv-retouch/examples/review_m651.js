"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("records").textContent);
const {rows} = data;
const version = "M6.5.1";
const levels = {light:"轻柔",balanced:"均衡",strong:"加强"};
const groups = {baseline:"基准组",holdout:"原留出组",selected:"指定人物",single:"单图"};
const reasons = {skip_detection:"未检出",skip_selection:"主体待确认",skip_pose:"姿态未通过",
  skip_mesh:"网格未通过",skip_mask:"皮肤区域不足",skip_no_change:"无有效变化",
  skip_partial:"脸部超出裁片",skip_transparent:"透明区域"};
const proof = r => r.state==="candidate";
const identity = ({round,input_sha256,group,state,chosen,proof}) =>
  ({round,input_sha256,group,state,chosen,proof});
let notes = rows.map(r=>({...identity(r),rating:{light:null,balanced:null,strong:null},
  preference:null,decision:null,note:"",spots:r.points.map(()=>null)}));
const marked = n=>n.preference||n.decision||n.note||Object.values(n.rating).some(Boolean)||n.spots.some(Boolean);
let level=data.default, mode="wipe", current=-1, visible=[], zoom=false, spot=0;
for(const g of new Set(rows.map(r=>r.group))) $("group").add(new Option(groups[g]||g,g));
const points=rows.flatMap((r,i)=>r.points.map((p,j)=>({i,j})));
if(points.length)$("state").add(new Option("有疑点","spot"));
if(rows.some(r=>r.points.some(p=>p.applied))) $("state").add(new Option("已局部淡化","applied"));
const buttons=rows.map((r,i)=>{
  const button=document.createElement("button");
  const image=document.createElement("img");
  image.loading="lazy"; image.alt=""; image.src=r.root+(proof(r)?"original":"subjects")+".png";
  const label=document.createElement("span"), sub=document.createElement("small");
  label.textContent=r.source;
  const status=r.points.length?r.points.length+" 处疑点":proof(r)?"候选":reasons[r.state]||r.state;
  sub.textContent=groups[r.group]+" · "+status;
  label.append(sub); button.append(image,label); button.title=r.source+" · "+r.round;
  button.dataset.round=r.round; button.onclick=()=>openRow(i);
  $("gallery").append(button);
  return button;
});
// Mirror feedback_m651.py. Repeated photos with conflicting choices count
// once in the denominator but cannot increase any of the strength votes.
function summarize(entries,minimum){
  const sources=new Map();
  const votes={light:0,balanced:0,strong:0,original:0,none:0};
  const spots={keep:0,soften:0,uncertain:0,unrated:0};
  for(const item of entries){
    if(!proof(item))continue;
    for(const mark of item.spots)spots[mark||"unrated"]++;
    if(!item.preference)continue;
    if(!sources.has(item.input_sha256))sources.set(item.input_sha256,new Set());
    sources.get(item.input_sha256).add(item.preference);
  }
  let conflicts=0;
  for(const choices of sources.values()){
    if(choices.size===1)votes[choices.values().next().value]++;
    else conflicts++;
  }
  const n=sources.size,z=1.96;
  const best=Object.keys(levels).reduce((a,b)=>votes[b]>votes[a]?b:a);
  const p=n?votes[best]/n:0;
  const lower=n?(p+z*z/(2*n)-z*Math.sqrt((p*(1-p)+z*z/(4*n))/n))/(1+z*z/n):null;
  const status=n===0?"no_preferences":n<minimum?"insufficient":lower>.5?"recommended":"inconclusive";
  return {votes,spots,n,conflicts,lower,status,suggested:status==="recommended"?best:null};
}
const choices={...levels,original:"保留原片",none:"都不合适"};
const counts={};
for(const k in choices){
  const label=document.createElement("span"),value=document.createElement("b");
  label.textContent=choices[k]; label.append(value); $("voteList").append(label);counts[k]=value;
}
function updateFeedback(){
  const {votes,spots,n,conflicts,suggested,status}=summarize(notes,data.minSources);
  const start=levels[data.default]+(data.status==="recommended"?"（导入推荐）":"");
  for(const k in counts)counts[k].textContent=votes[k];
  $("defaultInfo").textContent=suggested?"建议试用"+levels[suggested]+" · "+n+" 票":
    "偏好统计 · "+n+" 张";
  $("defaultInfo").disabled=current<0;
  const reason={no_preferences:"尚未选择整张偏好。起始档为"+start+"。",
    insufficient:"已有 "+n+" 张原片投票，还需 "+(data.minSources-n)+" 张才能评估推荐档。",
    inconclusive:"已统计 "+n+" 张原片，偏好分散，暂无明确推荐。",
    recommended:"已统计 "+n+" 张原片，建议试用"+levels[suggested]+"档。"};
  $("voteStatus").textContent=reason[status]+(conflicts?" 其中 "+conflicts+" 张的偏好存在冲突。":"");
  $("voteStatus").dataset.status=status;
  $("voteRule").textContent="整张偏好按原片去重。冲突选择只计入总数。至少 "+data.minSources+
    " 张有偏好，且某档得票比例的 Wilson 95% 区间下限超过 50% 时才推荐。试用只切换当前预览。";
  $("tryLevel").hidden=!suggested||current<0||!proof(rows[current]);
  if(suggested)$("tryLevel").textContent="试用"+levels[suggested]+"档";
  $("spotStats").hidden=!points.length;
  $("spotStats").textContent="疑点 "+points.length+" 处　保留 "+spots.keep+"　淡化 "+spots.soften+
    "　难判断 "+spots.uncertain+"　待评 "+spots.unrated+"。局部试淡只供比较，标注不会改图。";
  $("nextPoint").hidden=!spots.unrated;
}
$("defaultInfo").onclick=()=>$("calibration").focus();
$("tryLevel").onclick=()=>{
  const {suggested}=summarize(notes,data.minSources);
  if(!suggested||current<0||!proof(rows[current]))return;
  $("level-"+suggested).click();
  $("levels").scrollIntoView({block:"start"});
};
$("nextPoint").onclick=()=>{
  const start=points.findIndex(p=>p.i===current&&p.j===spot)+1;
  const next=points.slice(start).concat(points.slice(0,start)).find(p=>!notes[p.i].spots[p.j]);
  if(!next)return;
  if(!visible.includes(next.i)){
    $("group").value=""; $("state").value="spot"; filter();
  }
  openRow(next.i);spot=next.j;view();
  $("detail").scrollIntoView({block:"center"});
};
function progress(){
  $("progress").textContent="已标注 "+notes.filter(marked).length+" / "+rows.length;
  buttons.forEach((b,i)=>b.querySelector("small").style.color=marked(notes[i])?"#a7dcd8":"");
  updateFeedback();
}
function resize(){
  const image=$("original"), box=$("viewport");
  if(current<0||!image.naturalWidth)return;
  const w=image.naturalWidth*($("stage").classList.contains("pair")?2:1), h=image.naturalHeight;
  const limit=rows[current].points[spot]?.preview && innerWidth>850
    ? Math.max(285,Math.min(innerHeight*.61,innerHeight-515)) : innerHeight*.61;
  const scale=zoom?1:Math.min(box.clientWidth/w,limit/h);
  $("stage").style.width=Math.floor(w*scale)+"px";
  $("stage").style.height=Math.floor(h*scale)+"px";
  const p=rows[current].points[spot];
  $("pin").hidden=!p||mode!=="map";
  if(p){
    $("pin").style.left=(p.x+.5)*100/image.naturalWidth+"%";
    $("pin").style.top=(p.y+.5)*100/image.naturalHeight+"%";
  }
}
$("original").onload=resize;
new ResizeObserver(resize).observe($("viewport"));
function showSpot(r){
  const p=r.points[spot];
  $("detail").hidden=!p;
  $("trial").hidden=$("previewTools").hidden=!p?.preview;
  $("detail").classList.toggle("hasTrial",!!p?.preview);
  if(!p)return;
  const scale=Math.min(4,Math.max(1,Math.floor(28/p.radius)));
  $("spotIndex").textContent="疑点 "+(spot+1)+" / "+r.points.length;
  $("spotInfo").textContent=(p.applied?"已局部淡化":p.preview?"独立试淡，候选未变":"仅供复核，未单独淡化")+" · 放大 "+scale+" 倍";
  $("mark").value=notes[current].spots[spot]||"";
  $("spotPrev").disabled=spot===0; $("spotNext").disabled=spot===r.points.length-1;
  $("spotBefore").src=r.root+"original.png"; $("spotAfter").src=r.root+level+".png";
  $("spotLevel").textContent=levels[level];
  const radius=Math.min(58,Math.max(19,scale*p.radius*1.45));
  $("detail").style.setProperty("--ring",(68-radius)+"px");
  $("detail").style.setProperty("--circle",2*radius+"px");
  for(const id of ["spotBefore","spotAfter"]){
    $(id).style.transform="scale("+scale+") translate("+(-p.x-.5)+"px,"+(-p.y-.5)+"px)";
  }
  if(p.preview){
    const test=p.preview[level];
    $("trialImage").src=test.src;
    $("trialImage").style.transform="scale("+scale+") translate("+(-p.preview.x-.5)+"px,"+(-p.preview.y-.5)+"px)";
    $("trialBase").src=$("spotAfter").src;
    $("trialBase").style.transform=$("spotAfter").style.transform;
    $("previewStats").textContent="试淡改变 "+test.changed+" 像素，最多提亮 "+test.lift+" 级";
    $("showArea").hidden=!test.runs.length;
    const ctx=$("coverage").getContext("2d");
    ctx.clearRect(0,0,136,136);
    ctx.fillStyle="rgba(0,218,210,.74)";
    for(const [dx,dy,width] of test.runs){
      ctx.fillRect(68+(dx-.5)*scale,68+(dy-.5)*scale,width*scale,scale);
    }
    showLocalBase(false);
  }
}
const percent=v=>Number.isFinite(v)?(v*100).toFixed(1)+"%":"—";
function view(){
  if(current<0)return;
  const r=rows[current], candidate=proof(r), map=candidate&&mode==="map";
  const wipe=candidate&&mode==="wipe", old=candidate&&!map&&$("base").value==="previous";
  const left=old?"M6.5 "+levels[level]:"原片";
  const path=old?data.prefix+"paired/"+r.round+"-"+level+".png":r.root+(map?"maps":candidate?"original":"subjects")+".png";
  if($("original").getAttribute("src")!==path) $("original").src=path;
  $("original").alt=map?"作用图":candidate?left+"裁片":"人物编号";
  $("stage").className=candidate?mode:"";
  $("candidate").hidden=!candidate||map;
  $("divider").hidden=$("slider").hidden=$("hold").hidden=!wipe;
  $("baseLabel").hidden=!candidate||map; $("legend").hidden=!map;
  $("left").textContent=left;
  $("hint").textContent=!candidate?(reasons[r.state]||r.state)+" · 仅展示人物编号图":
    mode==="pair"?"左侧为"+left+"，右侧为新版"+levels[level]+"档":"";
  $("zoom").setAttribute("aria-pressed",zoom);
  $("zoom").textContent=zoom?"适应窗口":"原像素 100%";
  $("subjects").href=r.root+"subjects.png";
  for(const id of ["levels","modes","numbers","full","crop","maps","rateLabel","preferLabel"]) $(id).hidden=!candidate;
  $("skipLabel").hidden=candidate;
  showSpot(r);
  if(candidate){
    $("candidate").src=r.root+level+".png";
    for(const k in levels) $("level-"+k).setAttribute("aria-pressed",level===k);
    for(const m of ["wipe","pair","map"]) $("mode-"+m).setAttribute("aria-pressed",mode===m);
    $("right").textContent="新版 "+levels[level]; $("rateTitle").textContent=levels[level]+"档评价";
    $("rating").value=notes[current].rating[level]||"";
    $("crop").href=r.root+"original.png"; $("maps").href=r.root+"maps.png";
    $("full").href=r.root+"portrait_"+level+".png";
    $("full").textContent="原尺寸候选 · "+levels[level];
    const {previous:a,current:b}=r.levels[level];
    $("texture").textContent=percent(b.texture_ratio); $("tone").textContent=percent(b.tone_ratio);
    $("changed").textContent=b.changed.toLocaleString(); $("delta").textContent=b.max_delta;
    $("visibility").textContent="核心皮肤中通道差至少 3 级的像素占比　M6.5 "+percent(a.fraction_ge3)+"　→　新版 "+percent(b.fraction_ge3);
    $("priorMetrics").textContent="M6.5 同档相对原片　高频 "+percent(a.texture_ratio)+"　中频 "+percent(a.tone_ratio);
  }
  resize();
}
function openRow(i){
  current=i; spot=0; zoom=false;
  updateFeedback();
  $("empty").hidden=i>=0; $("panel").hidden=i<0;
  buttons.forEach((b,j)=>b.setAttribute("aria-current",i===j));
  if(i<0)return;
  const card=buttons[i].getBoundingClientRect(), gallery=$("gallery"), area=gallery.getBoundingClientRect();
  if(card.top<area.top||card.bottom>area.bottom)gallery.scrollTop+=card.top-area.top;
  if(card.left<area.left||card.right>area.right)gallery.scrollLeft+=card.left-area.left;
  const index=visible.indexOf(i), r=rows[i];
  $("name").textContent=r.source;
  $("info").textContent=groups[r.group]+" · "+r.round+" · 编号 "+(r.chosen??"—");
  $("counter").textContent=(index+1)+" / "+visible.length;
  $("prev").disabled=index===0; $("next").disabled=index===visible.length-1;
  for(const id of ["note","preference","decision"]) $(id).value=notes[i][id]||"";
  view();
}
function filter(){
  visible=[];
  const group=$("group").value, state=$("state").value;
  rows.forEach((r,i)=>{
    const match=(!group||r.group===group)&&(!state||state===(proof(r)?"candidate":"skip")||
      state==="spot"&&r.points.length||state==="applied"&&r.points.some(p=>p.applied));
    buttons[i].hidden=!match;
    if(match)visible.push(i);
  });
  openRow(visible.includes(current)?current:visible[0]??-1);
}
$("group").onchange=$("state").onchange=filter;
$("base").onchange=view;
$("prev").onclick=()=>openRow(visible[visible.indexOf(current)-1]);
$("next").onclick=()=>openRow(visible[visible.indexOf(current)+1]);
for(const k in levels) $("level-"+k).onclick=()=>{level=k;if(mode==="map")mode="wipe";view()};
for(const m of ["wipe","pair","map"]) $("mode-"+m).onclick=()=>{mode=m;view()};
$("spotPrev").onclick=()=>{spot--;view()};
$("spotNext").onclick=()=>{spot++;view()};
$("locate").onclick=()=>{mode="map";zoom=false;view();$("viewport").scrollIntoView({block:"nearest"})};
$("zoom").onclick=()=>{
  zoom=!zoom;view();
  const box=$("viewport"), p=rows[current].points[spot], img=$("original");
  const focus=p&&mode==="map";
  box.scrollTop=(focus?(p.y+.5)/img.naturalHeight:.5)*box.scrollHeight-box.clientHeight/2;
  box.scrollLeft=(focus?(p.x+.5)/img.naturalWidth:.5)*box.scrollWidth-box.clientWidth/2;
};
function cut(){$("stage").style.setProperty("--cut",$("split").value+"%")}
$("split").oninput=cut;
$("stage").onpointerdown=$("stage").onpointermove=e=>{
  if(!e.isPrimary||!$("stage").classList.contains("wipe"))return;
  if(e.type==="pointerdown")$("stage").setPointerCapture(e.pointerId);
  if(!$("stage").hasPointerCapture(e.pointerId))return;
  const box=$("stage").getBoundingClientRect();
  $("split").value=Math.round(100*(e.clientX-box.left)/box.width);cut();
};
function showLocalBase(on){
  $("trialFrame").classList.toggle("showBase",on);
  $("trialCaption").textContent=on?"当前档":$("coverage").hidden?"局部试淡":"青色为试淡范围";
}
$("showArea").onclick=()=>{
  const show=$("coverage").hidden;
  $("coverage").hidden=!show;
  $("showArea").setAttribute("aria-pressed",show);
  $("showArea").textContent=show?"隐藏范围":"显示范围";
  showLocalBase(false);
};
function bindHold(button,change){
  button.onpointerdown=e=>{button.setPointerCapture(e.pointerId);change(true)};
  button.onkeydown=e=>{if(e.key===" "||e.key==="Enter"){e.preventDefault();change(true)}};
  for(const event of ["pointerup","pointercancel","lostpointercapture","blur","keyup"])
    button.addEventListener(event,()=>change(false));
}
bindHold($("hold"),on=>$("stage").classList.toggle("showBase",on));
bindHold($("localHold"),showLocalBase);
$("mark").onchange=()=>{notes[current].spots[spot]=$("mark").value||null;progress()};
$("rating").onchange=()=>{notes[current].rating[level]=$("rating").value||null;progress()};
for(const id of ["preference","decision","note"])$(id).oninput=()=>{notes[current][id]=$(id).value||(id==="note"?"":null);progress()};
$("save").onclick=()=>{
  const file=new Blob([JSON.stringify({version,labels:notes},null,2)],{type:"application/json"});
  const a=document.createElement("a");
  a.href=URL.createObjectURL(file);a.download="m651-review.json";a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
const valid=(id,v)=>v===null||[...$(id).options].some(o=>o.value&&o.value===v);
function parseLabels(payload){
  if(payload.version!==version||!Array.isArray(payload.labels)||payload.labels.length!==rows.length)throw Error();
  const byRound=new Map(payload.labels.map(v=>[v.round,v]));
  return rows.map((r,i)=>{
    const item=byRound.get(r.round), key=identity(r);
    if(!item||Object.keys(item).length!==Object.keys(notes[i]).length||
       !Object.keys(key).every(k=>item[k]===key[k])||typeof item.note!=="string"||
       !valid("preference",item.preference)||!valid("decision",item.decision)||
       !item.rating||Object.keys(item.rating).length!==3||!Object.keys(levels).every(k=>valid("rating",item.rating[k]))||
       !Array.isArray(item.spots)||item.spots.length!==r.points.length||!item.spots.every(v=>valid("mark",v)))throw Error();
    if(proof(r)?item.decision!==null:item.preference!==null||Object.values(item.rating).some(Boolean))throw Error();
    return item;
  });
}
$("load").onchange=async e=>{
  const file=e.target.files[0];
  if(!file)return;
  try{
    const replacement=parseLabels(JSON.parse(await file.text()));
    if(notes.some(marked)&&!confirm("用文件中的标注替换当前内容吗？"))return;
    notes=replacement;progress();openRow(current);
  }catch{alert("导入失败。请核对版本、试修记录和标注内容。现有标注已保留。")}
  finally{e.target.value=""}
};
if(data.prefix&&points.length)$("state").value="spot";
filter();progress();
