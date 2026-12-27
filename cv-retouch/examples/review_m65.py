"""Build a local, file-only M6.5 proof gallery with portable review notes."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

import numpy as np


def strongest_spot(report, result):
    count = report['spots']['regions']
    if not count:
        return None
    u,v,r,b = report['patch_xyxy']
    with np.load(result/'corrections.npz', allow_pickle=False) as data:
        confidence = data['confidence']
    if confidence.shape!=(b-v,r-u) or not np.isfinite(confidence).all() or confidence.max()<=0:
        raise ValueError('Inconsistent spot map')
    y,x = np.unravel_index(np.argmax(confidence),confidence.shape)
    return dict(count=count, x=u+int(x), y=v+int(y))


def review_data(work):
    payload = (work/'evaluation.json').read_bytes()
    evaluation = json.loads(payload)
    if evaluation.get('ok') is not True:
        raise ValueError('Audit failed')
    comparison = work/'comparison.json'
    prior = None
    if comparison.is_file():
        pairs = json.loads(comparison.read_text('utf8'))
        if pairs['evaluation_sha256']!=hashlib.sha256(payload).hexdigest():
            raise ValueError('Rebuild comparison after audit')
        prior = {r['round']:r['levels']['m643'] for r in pairs['rows']}
    rows, rounds = [], set()
    for row in evaluation['rows']:
        name = row['round']
        if (not name or name in ('.', '..') or any(c in name for c in '/\\:')
                or name in rounds):
            raise ValueError('Invalid or duplicate round')
        rounds.add(name)
        record = {k:row[k] for k in ('round', 'input_sha256', 'source', 'group', 'state')}
        record['root'] = quote(name, safe='') + '/result/'
        record['chosen'] = row['report'].get('chosen')
        record['proof'] = hashlib.sha256(json.dumps(row['report'],sort_keys=True).encode()).hexdigest()
        record['metrics'] = row.get('metrics') or {}
        files = ['subjects']
        if row['state'] == 'candidate':
            record['spot'] = strongest_spot(row['report'],work/name/'result')
            if prior is not None:
                if name not in prior or not (work/'comparison'/(name+'.png')).is_file():
                    raise ValueError('Missing previous crop for '+name)
                record['previous'] = 'comparison/'+quote(name, safe='')+'.png'
                record['previous_metrics'] = prior[name]
            files.extend(('original', 'maps'))
            for level in ('light', 'balanced', 'strong'):
                files.extend((level, 'portrait_'+level))
                if level not in record['metrics']:
                    raise ValueError('Missing metrics for '+name)
        if not all((work/name/'result'/(f+'.png')).is_file() for f in files):
            raise ValueError('Incomplete proof assets for '+name)
        rows.append(record)
    if not rows:
        raise ValueError('Empty review')
    return sorted(rows, key=lambda r:r['state']!='candidate')


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>肤质精修 · M6.5 审片</title>
<style>
:root{color-scheme:dark;--fg:#f2f2ef;--dim:#abb7bc;--border:#364147;--warm:#f1ce98;--surface:#191f23}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:#101417;color:var(--fg);font:14px/1.55 "Segoe UI","Microsoft YaHei",sans-serif}
main,header{max-width:1550px;margin:auto;padding:18px clamp(12px,2.4vw,38px)}
header,nav,.bar,.tools,.tabs,.links{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header,.bar,.tools{justify-content:space-between}
header{border-bottom:1px solid var(--border);padding-block:20px}
h1,h2,p{margin:0}h1{font-size:21px;letter-spacing:.05em}h2{font-size:18px;overflow-wrap:anywhere}
.tag{font:600 11px/1.8 Consolas,monospace;color:var(--warm);letter-spacing:.16em}
#progress,#filters,small,p,.links{color:var(--dim);font-size:13px}
button,select,input,textarea,.file{font:inherit;accent-color:var(--warm)}
button,select,.file,textarea{color:var(--fg);border-radius:7px;background:#242c31;padding:7px 11px;border:1px solid var(--border)}
button,select,.file,input[type=range]{cursor:pointer}
button:hover,.file:hover,select:hover,.file:focus-within{border-color:var(--warm)}
[aria-pressed=true],#save{background:var(--warm);border-color:var(--warm);color:#24231e;font-weight:600}
button:disabled{opacity:.45;cursor:default}
.file{position:relative}.file input{position:absolute;opacity:0;inset:0;width:100%;cursor:pointer}
a{color:#a7dcd8;text-underline-offset:4px;text-decoration-thickness:1px}
main{display:grid;grid-template-columns:245px 1fr;gap:23px;align-items:start}
aside{position:sticky;top:8px}
#filters{display:grid;gap:8px;grid-template-columns:1fr 1fr;margin-bottom:12px}
#filters select{display:block;width:100%;margin-top:3px}
#gallery{display:grid;align-content:start;gap:6px;max-height:calc(100dvh - 134px);overflow:auto;padding-right:5px;scrollbar-width:thin}
#gallery button{display:grid;grid-template-columns:46px 1fr;gap:9px;text-align:left;align-items:center;background:transparent;border-color:transparent;padding:6px}
#gallery button[aria-current=true]{background:#2c3030;border-color:var(--warm)}
#gallery button:hover{background:var(--surface)}
#gallery img{width:46px;height:52px;object-fit:cover;border-radius:5px}
#gallery span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#gallery small{display:block;font-size:12px}#gallery b{color:#a7dcd8}
.bar{margin-bottom:13px}.tools{padding:10px;background:var(--surface);border-radius:10px 10px 0 0}
.tabs{gap:4px}.tabs button{font-size:14px}
#viewport{padding:0;display:flex;max-height:62dvh;overflow:auto;background:#090c0f;min-height:200px}
#stage{margin:auto;flex:none;position:relative;display:flex;align-items:stretch}
#stage img{display:block;object-fit:contain;width:100%;height:100%;user-select:none}
#stage.wipe #candidate{position:absolute;inset:0;clip-path:inset(0 0 0 var(--cut))}
#stage.pair img{width:50%}
#divider{position:absolute;top:0;bottom:0;left:var(--cut);border-left:1px solid white;box-shadow:0 0 3px #000;pointer-events:none}
#stage.wipe{cursor:ew-resize;touch-action:pan-y}
#slider{display:flex;align-items:center;gap:12px;color:var(--dim)}#split{flex:1}
#caption{background:var(--surface);border-radius:0 0 10px 10px;padding:12px 16px;font-size:13px;text-align:center}
#detail{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:12px;padding:10px;background:var(--surface);margin-top:10px;border-radius:8px}
#detail p{flex:1 0 170px;max-width:290px}
figure{margin:0;text-align:center}
.magnify{width:136px;height:136px;overflow:hidden;position:relative;background:#090c0f;border-radius:6px}
.magnify img{position:absolute;left:50%;top:50%;transform-origin:0 0;image-rendering:pixelated}
.magnify::after{content:"";position:absolute;inset:43px;border:1px solid var(--warm);border-radius:50%}
.links{margin-top:10px;gap:16px}.links a{padding:3px}
#metrics{display:grid;grid-template-columns:repeat(4,1fr);margin:15px 0 8px;gap:10px}
#metrics div{padding:9px 15px;border:1px solid var(--border);border-radius:8px}
#metrics b{display:block;font-size:19px;font-weight:500;font-variant-numeric:tabular-nums}
form{display:grid;grid-template-columns:1fr 1fr 2fr;gap:14px;margin:15px 0}
form select,textarea{display:block;width:100%;margin-top:4px}
textarea{height:40px;resize:vertical}
[hidden]{display:none!important}
@media(max-width:850px){
 main{grid-template-columns:1fr;padding-block:10px;gap:12px}
 aside{position:static}#gallery{display:flex;padding:0 0 6px;max-height:none}#gallery button{flex:none;width:168px}
 #filters{display:flex;align-items:center;margin-bottom:8px}#filters label{flex:1}#filters label select{margin-top:0}
 form{grid-template-columns:1fr 1fr}form label:last-child{grid-column:1/-1}
 #metrics{grid-template-columns:1fr 1fr}#metrics div{padding:7px 10px}
 .tools{gap:7px}.tools button{padding:6px 9px}
 header{padding-block:10px}nav{gap:6px}#progress{font-size:12px}
}
</style>
<header>
<div><div class="tag">CV RETOUCH　 /　 M6.5</div><h1>肤质精修 · 对照审片</h1></div>
<nav><output id="progress"></output><button id="save">导出标注</button>
<label class="file">导入标注<input type="file" id="load" accept=".json"></label></nav>
</header>
<main>
<aside>
<div id="filters">
<label>样本组<select id="group"><option value="">全部</option></select></label>
<label>处理结果<select id="state"><option value="">全部</option><option value="candidate">有候选</option><option value="skip">跳过</option></select></label>
</div>
<div id="gallery" aria-label="照片列表"></div>
</aside>
<p id="empty" hidden>当前筛选没有结果，请调整左侧筛选条件。</p>
<section id="panel">
<div class="bar">
<div><small id="info"></small><h2 id="name"></h2></div>
<nav><button id="prev" aria-label="上一张">←</button><output id="counter"></output><button id="next" aria-label="下一张">→</button></nav>
</div>
<div class="tools">
<div class="tabs" id="levels"><button id="level-light">轻柔</button><button id="level-balanced">均衡</button><button id="level-strong">加强</button></div>
<div class="tabs" id="modes"><button id="mode-wipe">滑动</button><button id="mode-pair">并排</button><button id="mode-map">作用图</button></div>
<label id="baseLabel">对照 <select id="base"><option value="original">原片</option><option value="previous">M6.4.3</option></select></label>
<button id="zoom">原像素 100%</button>
</div>
<div id="viewport">
<div id="stage" style="--cut:50%">
<img id="original" alt="原片裁片" draggable="false"><img id="candidate" alt="候选裁片" draggable="false"><span id="divider"></span>
</div>
</div>
<div id="caption">
<div id="slider"><span id="left">原片</span><input id="split" type="range" min="0" max="100" value="50" aria-label="对比分界位置"><span id="right"></span></div>
<p id="legend" hidden><span style="color:#ffa736">● 疑似瑕疵</span>　<span style="color:#1ae0da">● 提亮</span>　<span style="color:#ae73f3">● 压暗</span>　显示三档共用的处理区域</p>
<p id="hint"></p>
</div>
<div id="detail" hidden>
<p id="spotInfo"></p>
<figure><div class="magnify"><img id="spotBefore" alt="疑点原片局部"></div><figcaption>原片</figcaption></figure>
<figure><div class="magnify"><img id="spotAfter" alt="疑点候选局部"></div><figcaption id="spotLevel"></figcaption></figure>
</div>
<div class="links">
<a id="full" target="_blank" rel="noopener">原尺寸候选</a>
<a id="crop" target="_blank" rel="noopener">原片裁片</a>
<a id="maps" target="_blank" rel="noopener">作用图</a>
<a id="subjects" target="_blank" rel="noopener">人物编号</a>
</div>
<div id="numbers">
<div id="metrics">
<div><small>改动像素</small><b id="changed"></b></div>
<div><small>最大通道差</small><b id="delta"></b></div>
<div><small>高频纹理比</small><b id="texture"></b></div>
<div><small>中频明暗比</small><b id="tone"></b></div>
</div>
<p>两项比值均为处理后与原片的频带均方根之比，100% 表示幅度相同。数值仅供技术复核。</p>
<p id="priorMetrics" hidden></p>
</div>
<form autocomplete="off">
<label id="preferLabel">整张偏好<select id="preference">
<option value="">未选择</option><option value="original">保留原片</option>
<option value="light">轻柔</option><option value="balanced">均衡</option><option value="strong">加强</option>
<option value="none">都不合适</option>
</select></label>
<label id="rateLabel"><span id="rateTitle"></span><select id="rating"><option value="">未评价</option>
<option value="natural">自然</option><option value="weak">过轻</option><option value="strong">过重</option>
<option value="artifact">有瑕疵</option><option value="uncertain">难判断</option>
</select></label>
<label id="skipLabel">跳过判断<select id="decision"><option value="">未评价</option>
<option value="correct_skip">合理跳过</option><option value="false_reject">疑似误拒</option>
<option value="uncertain">难判断</option></select></label>
<label>备注<textarea rows="1" id="note" placeholder="需复核的部位、原因"></textarea></label>
</form>
<p>各档评价分别保存，整张偏好和备注共用。关闭前请导出全部标注。导出不会保存成片或更新工作台偏好。</p>
</section>
</main>
<script type="application/json" id="records">__DATA__</script>
<script>
'use strict';
const rows=JSON.parse(document.getElementById('records').textContent);
const $=id=>document.getElementById(id);
const levels={light:'轻柔',balanced:'均衡',strong:'加强'};
const groups={baseline:'基准组',holdout:'原留出组',selected:'指定人物',single:'单图'};
const reasons={skip_detection:'未检出',skip_pose:'姿态未通过',skip_mesh:'网格未通过',skip_selection:'主体待确认',skip_mask:'皮肤区域不足',skip_no_change:'无有效变化',skip_transparent:'透明区域',skip_partial:'脸部超出裁片'};
const candidate=r=>r.state==='candidate';
const identity=r=>({round:r.round,input_sha256:r.input_sha256,group:r.group,state:r.state,chosen:r.chosen,proof:r.proof});
const ratingKeys=Object.keys(levels);
let notes=rows.map(r=>({...identity(r),rating:{light:null,balanced:null,strong:null},preference:null,decision:null,note:''}));
const marked=v=>v.note||v.decision||v.preference||Object.values(v.rating).some(Boolean);
for(const group of new Set(rows.map(r=>r.group))) $('group').add(new Option(groups[group]||group,group));
if(rows.some(r=>r.spot)) $('state').add(new Option('疑似瑕疵','spot'));
let current=0, visible=[], mode='wipe', level='balanced', zoom=false;
const buttons=rows.map((r,i)=>{
  const btn=document.createElement('button');
  const img=document.createElement('img');
  img.loading='lazy'; img.alt=''; img.src=r.root+(candidate(r)?'original':'subjects')+'.png';
  const label=document.createElement('span');
  label.textContent=r.source;
  const sub=document.createElement('small');
  sub.textContent=(groups[r.group]||r.group)+' · '+(r.spot?'疑似瑕疵':candidate(r)?'候选':(reasons[r.state]||'跳过'));
  label.appendChild(sub);
  btn.append(img,label);
  btn.title=r.source+' · '+r.round;
  btn.dataset.round=r.round;
  btn.onclick=()=>openRow(i);
  $('gallery').appendChild(btn);
  return btn;
});
function progress(){
  $('progress').textContent='已标注 '+notes.filter(marked).length+' / '+rows.length;
  buttons.forEach((btn,i)=>btn.querySelector('small').style.color=marked(notes[i])?'#a7dcd8':'');
}
function resize(){
  const img=$('original');
  if(!img.naturalWidth||current<0)return;
  const columns=mode==='pair'&&candidate(rows[current])?2:1;
  const w=img.naturalWidth*columns,h=img.naturalHeight;
  const scale=zoom?1:Math.min($('viewport').clientWidth/w,window.innerHeight*.61/h);
  $('stage').style.width=Math.floor(w*scale)+'px';
  $('stage').style.height=Math.floor(h*scale)+'px';
}
new ResizeObserver(resize).observe($('viewport'));
$('original').onload=resize;
function view(){
  if(current<0)return;
  const row=rows[current], proof=candidate(row), wiping=proof&&mode==='wipe', map=proof&&mode==='map';
  $('baseLabel').hidden=!proof||map||!row.previous;
  const prior=!$('baseLabel').hidden&&$('base').value==='previous';
  const left=prior?'M6.4.3':'原片';
  const path=prior?row.previous:row.root+(map?'maps':proof?'original':'subjects')+'.png';
  if($('original').getAttribute('src')!==path) $('original').src=path;
  $('original').alt=map?'作用图':proof?left+'裁片':'人物编号';
  $('left').textContent=left;
  $('stage').className=proof?mode:'';
  $('candidate').hidden=!proof||map;
  $('divider').hidden=$('slider').hidden=!wiping;
  $('legend').hidden=!map;
  $('hint').textContent=!proof?(reasons[row.state]||row.state)+' · 仅展示人物编号图':
    mode==='pair'?'左侧为'+left+'，右侧为'+levels[level]+'档':'';
  $('zoom').setAttribute('aria-pressed',zoom);
  $('zoom').textContent=zoom?'适应窗口':'原像素 100%';
  $('subjects').href=row.root+'subjects.png';
  for(const id of ['levels','modes','numbers','full','crop','maps','rateLabel','preferLabel']) $(id).hidden=!proof;
  $('skipLabel').hidden=proof;
  $('detail').hidden=!row.spot;
  if(row.spot){
    const {x,y,count}=row.spot;
    $('spotInfo').textContent='疑点 '+count+' 处。圆圈标出响应最强的位置，局部放大 4 倍。请核对妆点、发丝或饰品边缘。';
    $('spotLevel').textContent=levels[level];
    $('spotBefore').src=row.root+'original.png';
    $('spotAfter').src=row.root+level+'.png';
    for(const id of ['spotBefore','spotAfter'])
      $(id).style.transform='scale(4) translate('+(-x-.5)+'px,'+(-y-.5)+'px)';
  }
  if(proof){
    $('candidate').src=row.root+level+'.png';
    for(const k of ratingKeys) $('level-'+k).setAttribute('aria-pressed',level===k);
    for(const m of ['wipe','pair','map']) $('mode-'+m).setAttribute('aria-pressed',mode===m);
    $('right').textContent=levels[level];
    $('rateTitle').textContent=levels[level]+'档评价';
    $('rating').value=notes[current].rating[level]||'';
    $('crop').href=row.root+'original.png'; $('maps').href=row.root+'maps.png';
    $('full').href=row.root+'portrait_'+level+'.png';
    $('full').textContent='原尺寸候选 · '+levels[level];
    const metrics=row.metrics[level];
    const ratio=v=>Number.isFinite(v)?(v*100).toFixed(1)+'%':'—';
    $('priorMetrics').hidden=!prior;
    if(prior) $('priorMetrics').textContent='M6.4.3 相对原片　高频纹理比 '+ratio(row.previous_metrics.texture_ratio)+'　中频明暗比 '+ratio(row.previous_metrics.tone_ratio);
    $('texture').textContent=ratio(metrics.texture_ratio);
    $('tone').textContent=ratio(metrics.tone_ratio);
    $('changed').textContent=metrics.changed.toLocaleString();
    $('delta').textContent=metrics.max_delta;
  }
  resize();
}
function openRow(index){
  current=index;
  $('empty').hidden=index>=0; $('panel').hidden=index<0;
  buttons.forEach((btn,i)=>btn.setAttribute('aria-current',i===index));
  if(index<0)return;
  const item=buttons[index],gallery=$('gallery');
  const rect=item.getBoundingClientRect(), frame=gallery.getBoundingClientRect();
  if(rect.bottom>frame.bottom||rect.top<frame.top) gallery.scrollTop+=rect.top-frame.top;
  if(rect.left<frame.left||rect.right>frame.right) gallery.scrollLeft+=rect.left-frame.left;
  const place=visible.indexOf(index);
  const row=rows[index];
  $('name').textContent=row.source;
  $('info').textContent=(groups[row.group]||row.group)+' · '+row.round+' · 编号 '+(row.chosen??'—');
  $('counter').textContent=(place+1)+' / '+visible.length;
  $('prev').disabled=place===0;
  $('next').disabled=place===visible.length-1;
  for(const id of ['note','preference','decision']) $(id).value=notes[index][id]||'';
  zoom=false;
  view();
}
function filter(){
  visible=[];
  rows.forEach((r,i)=>{
    const state=$('state').value;
    const match=(!$('group').value||$('group').value===r.group)&&
      (!state||(state==='spot'?r.spot:state===(candidate(r)?'candidate':'skip')));
    buttons[i].hidden=!match;
    if(match)visible.push(i);
  });
  openRow(visible.includes(current)?current:(visible[0]??-1));
}
$('group').onchange=$('state').onchange=filter;
$('base').onchange=view;
$('prev').onclick=()=>openRow(visible[visible.indexOf(current)-1]);
$('next').onclick=()=>openRow(visible[visible.indexOf(current)+1]);
for(const k of ratingKeys) $('level-'+k).onclick=()=>{level=k;if(mode==='map')mode='wipe';view()};
for(const m of ['wipe','pair','map']) $('mode-'+m).onclick=()=>{mode=m;view()};
$('zoom').onclick=()=>{
  zoom=!zoom;view();
  const box=$('viewport');
  box.scrollTop=(box.scrollHeight-box.clientHeight)/2;
  box.scrollLeft=(box.scrollWidth-box.clientWidth)/2;
};
function moveCut(){ $('stage').style.setProperty('--cut',$('split').value+'%') }
$('split').oninput=moveCut;
function pointer(e){
  if(!e.isPrimary||!$('stage').classList.contains('wipe')||$('stage').hidden)return;
  if(e.type==='pointerdown')$('stage').setPointerCapture(e.pointerId);
  if(!$('stage').hasPointerCapture(e.pointerId))return;
  const bounds=$('stage').getBoundingClientRect();
  $('split').value=Math.round(100*(e.clientX-bounds.left)/bounds.width);
  moveCut();
}
$('stage').onpointerdown=$('stage').onpointermove=pointer;
$('rating').onchange=()=>{notes[current].rating[level]=$('rating').value||null;progress()};
for(const id of ['preference','decision','note']) $(id).oninput=()=>{notes[current][id]=$(id).value||(id==='note'?'':null);progress()};
const version='M6.5';
$('save').onclick=()=>{
  const out=new Blob([JSON.stringify({version,labels:notes},null,2)],{type:'application/json'});
  const link=document.createElement('a');
  link.href=URL.createObjectURL(out);link.download='m65-review.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),5000);
};
const valid=(id,value)=>value===null||[...$(id).options].some(o=>o.value&&o.value===value);
$('load').onchange=async e=>{
  const file=e.target.files[0];
  if(!file)return;
  try{
    const data=JSON.parse(await file.text());
    if(data.version!==version||!Array.isArray(data.labels)||data.labels.length!==rows.length)throw Error();
    const byRound=new Map(data.labels.map(r=>[r.round,r]));
    const pending=rows.map(row=>{
      const v=byRound.get(row.round);
      const key=identity(row);
      if(!v||!Object.keys(key).every(k=>v[k]===key[k])||typeof v.note!=='string'||
         !valid('preference',v.preference)||!valid('decision',v.decision)||
         !ratingKeys.every(k=>valid('rating',v.rating[k])))throw Error();
      if(candidate(row)?v.decision!==null:v.preference!==null||ratingKeys.some(k=>v.rating[k]!==null))throw Error();
      return {...key,note:v.note,preference:v.preference,decision:v.decision,
              rating:Object.fromEntries(ratingKeys.map(k=>[k,v.rating[k]]))};
    });
    if(notes.some(marked)&&!confirm('要用文件中的标注替换当前内容吗？'))return;
    notes=pending;progress();openRow(current);
  }catch{alert('导入失败。请核对版本、试修轮次、照片和标注字段。现有标注已保留。')}
  finally{e.target.value=''}
};
filter();progress();
</script></html>"""


def generate(job):
    work = Path(job)/'work'
    data = json.dumps(review_data(work), ensure_ascii=False, allow_nan=False)
    safe = data.replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    target = work/'review.html'
    target.write_text(PAGE.replace('__DATA__',safe),encoding='utf8')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    print(generate(parser.parse_args().job))
