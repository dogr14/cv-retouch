'use strict';
const $ = id => document.getElementById(id);
const {rows, stages, levels} = cohort;
const names = ['基础磨皮','小脸提亮','眼下与法令纹','明暗塑形','局部肤色','综合光影'];
const strengths = ['轻柔','均衡','加强'];
const metrics = ['身份与神态','皮肤自然度','光影立体感','肤色协调','瑕疵改善','妆容与细节','整体完成度'];
const weights = [25,20,15,15,10,10,5];
const failures = ['身份改变','五官变形','明显塑料感','误改他人'];
const outcomes = ['改善','无明显差异','退步'];
const reasons = {
  skip_pose:'姿态不可靠', skip_mask:'蒙版未通过', skip_selection:'未能确定人物',
  skip_mesh:'关键点不可靠', skip_detection:'未检出可用人脸', insufficient_skin:'可用皮肤不足',
  matched:'满足脸颈匹配条件', different_light:'光照差异大', mixed_color:'颜色混杂或差异过大',
  no_overlap:'曝光无交集', already_close:'颜色已接近', disabled:'仅调整光影', unstable_overlap:'曝光交集不稳定'
};
const keys = stages.flatMap(s => levels.map(l => s+'/'+l));
const key = () => $('stage').value+'/'+$('level').value;
const title = k => {
  if (k === 'original') return '原片';
  const [s,l] = k.split('/');
  return s+' '+names[stages.indexOf(s)]+' · '+strengths[levels.indexOf(l)];
};
function options(el, entries) {
  el.replaceChildren(...entries.map(([id,text]) => new Option(text,id)));
}
const choices = a => a.map(v => [v,v]);
const blank = ['','待评'];
options($('stage'), stages.map((s,i) => [s,s+' '+names[i]]));
$('stage').value = stages.at(-1);
options($('level'), levels.map((l,i) => [l,strengths[i]]));
$('level').value = 'balanced';
options($('base'), [['original','原片'],['ref','实际基准'],...keys.map(k => [k,title(k)])]);
options($('pick'), [blank,['original','原片'],['tie','无明显差异'],...keys.map(k => [k,title(k)])]);
options($('verdict'), [blank,...choices(outcomes)]);
options($('suggest'), [blank,...choices([...strengths,'关闭','人工确认'])]);
function control(parent, text, type) {
  const label = document.createElement('label');
  const el = document.createElement(type);
  label.append(text, el);
  $(parent).append(label);
  return el;
}
const scores = metrics.map((m,i) => {
  const el = control('scores',m+' · '+weights[i]+'%', 'select');
  options(el, [['','—'],...choices([1,2,3,4,5])]);
  return el;
});
const flags = failures.map(f => {
  const el = control('flags',f,'input');
  el.type = 'checkbox';
  return el;
});
const scenes = [...new Set(rows.map(r => r.scene))];
options($('filter'), [['all','全部记录'],['candidate','有候选'],['skip','上游跳过'],...choices(scenes)]);
let row, visible, version = 0, original, views, drag;
const storageKey = 'review667:'+cohort.audits['M6.6.6'].sha256;
let reviews = {};
const candidate = r => r.state === 'candidate';
const id = () => row.id+'@'+key();
function grade(v) {
  if (v?.failures.length) return '不合格';
  if (!v || v.scores.some(n => !n)) return '待评分';
  return (v.scores.reduce((a,n,i) => a+n*weights[i],0)/100).toFixed(2)+' / 5';
}
function outcome(v) {
  return v?.failures.length ? '退步' : v?.verdict || '待评';
}
function summary(k) {
  const result = {};
  for (const scene of scenes) {
    const counts = {改善:0,无明显差异:0,退步:0,待评:0,跳过:0,不合格:0};
    for (const r of rows.filter(r => r.scene === scene)) {
      const v = reviews[r.id+'@'+k];
      counts[candidate(r) ? outcome(v) : '跳过']++;
      if (v?.failures.length) counts.不合格++;
    }
    result[scene] = counts;
  }
  return result;
}
function update() {
  const v = reviews[id()];
  $('total').textContent = grade(v)+(v?.failures.length ? ' · 已按退步统计' : '');
  $('progress').textContent = '本档已评 '+rows.filter(r => outcome(reviews[r.id+'@'+key()]) !== '待评').length
    +' / '+rows.filter(candidate).length;
}
function restore() {
  const v = reviews[id()];
  $('pick').value = reviews[row.id] || '';
  $('target').textContent = title(key());
  for (const f of ['verdict','suggest','notes']) $(f).value = v?.[f] || '';
  scores.forEach((s,i) => s.value = v?.scores[i] || '');
  flags.forEach((f,i) => f.checked = !!v?.failures.includes(failures[i]));
  update();
}
function persist() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(reviews));
    $('save').textContent = '本地已保存';
  } catch {
    $('save').textContent = '浏览器存储不可用，请导出';
  }
}
$('pick').onchange = () => { reviews[row.id] = $('pick').value; persist(); };
$('rating').oninput = () => {
  const failed = failures.filter((_,i) => flags[i].checked);
  if (failed.length) $('verdict').value = '退步';
  $('verdict').disabled = !!failed.length;
  reviews[id()] = {scores:scores.map(s => Number(s.value)), failures:failed,
    verdict:$('verdict').value, suggest:$('suggest').value, notes:$('notes').value};
  update();
  persist();
};
function validate(records) {
  for (const [k,v] of Object.entries(records)) {
    const r = rows.find(r => r.id === k.slice(0,3));
    if (!r || !candidate(r)) throw Error('未知记录');
    if (k === r.id && ['', 'original','tie',...keys].includes(v)) continue;
    if (k[3] !== '@' || !keys.includes(k.slice(4)) || !Array.isArray(v.scores)
        || v.scores.length !== 7 || !v.scores.every(n => Number.isInteger(n) && n>=0 && n<=5)
        || !Array.isArray(v.failures) || !v.failures.every(f => failures.includes(f))
        || !['',...outcomes].includes(v.verdict) || typeof v.notes !== 'string'
        || !['',...strengths,'关闭','人工确认'].includes(v.suggest)) throw Error('无效评分');
  }
  return records;
}
try {
  reviews = validate(JSON.parse(localStorage.getItem(storageKey) || '{}'));
} catch { $('save').textContent = '未读取到有效草稿'; }
$('export').onclick = () => {
  const data = {storageKey, reviews, metrics, weights, samples:rows.map(r => ({
    id:r.id, hash:r.hash, subject:r.subject, scene:r.scene, state:r.state})),
    report:Object.fromEntries(keys.map(k => [k,summary(k)]))};
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  link.download = 'review667-'+Date.now()+'.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),3000);
};
$('import').onclick = () => $('upload').click();
$('upload').onchange = async e => {
  try {
    const data = JSON.parse(await e.target.files[0].text());
    if (data.storageKey !== storageKey) throw Error('批次不同');
    const parsed = validate(data.reviews);
    if (Object.keys(parsed).some(k => k in reviews) && !confirm('导入将替换同一条目的草稿，继续吗？')) return;
    Object.assign(reviews, parsed);
    persist();
    restore();
    $('verdict').disabled = flags.some(f => f.checked);
  } catch { alert('无法导入，请检查批次与评分格式。'); }
  finally { e.target.value = ''; }
};

function modal(text, body) {
  $('title').textContent = text;
  $('detail').replaceChildren(body);
  document.querySelector('dialog').showModal();
}
$('close').onclick = () => document.querySelector('dialog').close();
$('summary').onclick = () => {
  const table = document.createElement('table');
  const counts = summary(key());
  for (const cells of [['场景',...Object.keys(Object.values(counts)[0])],
    ...scenes.map(s => [s,...Object.values(counts[s])])]) {
    const tr = table.insertRow();
    for (const value of cells) tr.insertCell().textContent = value;
  }
  modal(title(key())+' · 不合格已计入退步', table);
};
for (const name of ['neck','subjects']) $(name).onclick = () => {
  const im = new Image();
  im.src = row.id+'/'+name+'.png';
  modal(name === 'neck' ? '青色为面部，橙色为候选颈部' : '人物定位',im);
};

const canvases = [$('left'),$('right')];
let cx, cy, scale, mode = 'fit';
function paint() {
  if (!views) return;
  for (const [i,c] of canvases.entries()) {
    if (!c.clientWidth) continue;
    const w = Math.round(c.clientWidth*devicePixelRatio), h = Math.round(c.clientHeight*devicePixelRatio);
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    const ctx = c.getContext('2d');
    ctx.clearRect(0,0,w,h);
    ctx.imageSmoothingEnabled = scale < 1;
    ctx.imageSmoothingQuality = 'high';
    const dx = Math.round(w/2-cx*scale), dy = Math.round(h/2-cy*scale);
    ctx.drawImage(views[i],dx,dy,original.width*scale,original.height*scale);
    if (i && views[2] && $('mask').checked) {
      const [x,y,r,b] = row.box;
      ctx.drawImage(views[2],dx+x*scale,dy+y*scale,(r-x)*scale,(b-y)*scale);
    }
  }
}
function frame(nextMode) {
  mode = nextMode;
  if (!views) return;
  const [x,y,r,b] = mode === 'fit' || !row.box ? [0,0,original.width,original.height] : row.box;
  cx = (x+r)/2; cy = (y+b)/2;
  scale = mode === 'native' ? 1 : Math.min($('left').clientWidth/(r-x),$('left').clientHeight/(b-y))*devicePixelRatio;
  paint();
}
function zoom(factor) {
  if (!views) return;
  mode = 'free';
  scale = Math.min(16,Math.max(.01,scale*factor));
  paint();
}
for (const c of canvases) {
  c.onwheel = e => { e.preventDefault(); zoom(e.deltaY>0 ? .8 : 1.25); };
  c.onpointerdown = e => { c.setPointerCapture(e.pointerId); drag = [e.clientX,e.clientY]; };
  c.onlostpointercapture = () => drag = null;
  c.onpointermove = e => {
    if (!drag || !views) return;
    mode = 'free';
    cx = Math.max(0,Math.min(original.width,cx-(e.clientX-drag[0])*devicePixelRatio/scale));
    cy = Math.max(0,Math.min(original.height,cy-(e.clientY-drag[1])*devicePixelRatio/scale));
    drag = [e.clientX,e.clientY];
    paint();
  };
}
for (const name of ['fit','native','face']) $(name).onclick = () => frame(name);
$('plus').onclick = () => zoom(1.25);
$('minus').onclick = () => zoom(.8);
$('mask').onchange = paint;
window.onresize = () => mode === 'free' ? paint() : frame(mode);

async function image(file) {
  if (!file) return null;
  const im = new Image();
  im.src = row.id+'/'+file;
  await im.decode();
  return im;
}
function composite(tile) {
  // Use identical resampling for both panels, even when comparing with the original.
  const c = document.createElement('canvas');
  c.width = original.width; c.height = original.height;
  const ctx = c.getContext('2d');
  ctx.drawImage(original,0,0);
  if (tile) {
    const [x,y,r,b] = row.box;
    ctx.clearRect(x,y,r-x,b-y);
    ctx.drawImage(tile,x,y);
  }
  return c;
}
function strip(active) {
  $('strip').replaceChildren();
  if (!active) return;
  for (const [i,s] of ['original',...stages].entries()) {
    const button = document.createElement('button');
    const im = new Image();
    const v = row.variants[s+'/'+$('level').value];
    im.src = row.id+'/'+(v?.tile || 'face.png');
    button.append(im, i ? names[i-1] : '原片 · 左图');
    if (s === $('stage').value) button.className = 'selected';
    button.onclick = () => {
      if (i) $('stage').value = s;
      else $('base').value = 'original';
      render(!original);
    };
    $('strip').append(button);
  }
}
async function render(reset=false) {
  const seq = ++version;
  const active = candidate(row);
  const v = row.variants[key()];
  const ref = $('base').value === 'ref' ? v?.base : $('base').value;
  $('pair').classList.toggle('single',!active);
  for (const name of ['stage','level','base','mask','face','neck','pick']) $(name).disabled = !active;
  $('subjects').disabled = !row.subjects;
  $('rating').hidden = !active;
  $('meta').textContent = [row.scene,...row.tags,row.eye ? '眼距 '+row.eye+' px' : '', '未合入人工祛瑕'].filter(Boolean).join('　/　');
  $('caption').textContent = active ? title(key()) : '';
  $('reason').textContent = active ? reasons[row.neck] : row.selection.reason;
  $('info').textContent = '载入原尺寸图像…';
  strip(active);
  restore();
  $('verdict').disabled = flags.some(f => f.checked);
  if (!active) $('target').textContent = '上游跳过 · '+reasons[row.state];
  views = null;
  for (const c of canvases) c.getContext('2d').clearRect(0,0,c.width,c.height);
  try {
    const [photo,a,b,mask] = await Promise.all([reset ? image('original.png') : original,
      image(row.variants[ref]?.tile), image(v?.tile), image(v?.mask)]);
    if (seq !== version) return;
    original = photo;
    views = active ? [composite(a),composite(b),mask] : [original];
    $('info').textContent = active ? '本步基准　'+title(v.base)+'　/　'+
      (v.changed ? v.changed.toLocaleString()+' 像素改变' : '沿用基准') : '跳过 · '+reasons[row.state];
    if (reset) frame('fit'); else paint();
  } catch { if (seq === version) $('info').textContent = '图像载入失败，请核对本地文件。'; }
}
for (const name of ['stage','level','base']) $(name).onchange = () => render(!original);
function select(i) {
  row = visible[(i+visible.length)%visible.length];
  $('picker').value = row.id;
  original = null;
  render(true);
}
$('picker').onchange = () => select($('picker').selectedIndex);
$('next').onclick = () => select(visible.indexOf(row)+1);
$('prev').onclick = () => select(visible.indexOf(row)-1);
$('filter').onchange = () => {
  const f = $('filter').value;
  visible = rows.filter(r => f === 'all' || f === r.scene || f === r.state || f === 'skip' && !candidate(r));
  options($('picker'), visible.map(r => [r.id,r.id+'　'+r.photo+' · '+(r.subject ? '人物 '+r.subject : '未选人')
    +(candidate(r) ? '' : ' · 跳过')]));
  select(Math.max(0,visible.findIndex(candidate)));
};
$('filter').onchange();
