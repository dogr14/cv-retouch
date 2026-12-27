"""Generate an offline paired gallery. Optional verified votes set its opening level."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from urllib.parse import quote

from PIL import Image


def module(name):
    spec = importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


base = module('review_m65')
feedback = module('feedback_m651')


def records(work):
    audit = (work/'evaluation.json').read_bytes()
    pairs = json.loads((work/'paired.json').read_text('utf8'))
    if hashlib.sha256(audit).hexdigest()!=pairs['evaluation_sha256']:
        raise ValueError('Rebuild paired comparison')
    matches = {p['round']:p for p in pairs['rows']}
    reports = {r['round']:r['report'] for r in json.loads(audit)['rows']}
    data = base.review_data(work)
    for row in data:
        name = row['round']
        report = reports[name]
        if report['version']!='M6.5.1':
            raise ValueError('Expected M6.5.1 results')
        row['points'] = []
        if row['state']!='candidate':
            continue
        match = matches.pop(name)
        if match['source']!=row['source'] or match['subject']!=row['chosen']:
            raise ValueError('Mismatched pairing')
        row.pop('spot',None)
        row['levels'] = match['levels']
        row.pop('metrics')
        for level in feedback.LEVELS:
            if not (work/'paired'/(name+'-'+level+'.png')).is_file():
                raise ValueError('Missing previous crop')
        u,v,_,_ = report['patch_xyxy']
        row['points'] = [dict(p,x=p['x']+u,y=p['y']+v) for p in report['spots']['points']]
    if matches:
        raise ValueError('Unexpected comparison')
    return data


def review_inputs(work):
    manifest = work/'preview-audit.json'
    if not manifest.is_file():
        return records(work),''
    audit = json.loads(manifest.read_text('utf8'))
    origin = Path(audit['source'])/'work'
    if audit['ok'] is not True or not all(
            hashlib.sha256((folder/'evaluation.json').read_bytes()).hexdigest()==audit['evaluation_sha256']
            for folder in (work,origin)):
        raise ValueError('Trial and gallery no longer share the same audit')
    data = records(origin)
    prefix = quote(Path(os.path.relpath(origin,work)).as_posix(),safe='/')+'/'
    for row in data:
        row['root'] = prefix+row['root']
        for i,p in enumerate(row['points']):
            if p['applied']:
                continue
            run = audit['previews'][row['round']]
            spot = run['points'][str(i)]
            p['preview'] = dict(x=spot['x'],y=spot['y'])
            for level in feedback.LEVELS:
                info = spot['levels'][level]
                path = work/run['round']/'result'/info['file']
                with Image.open(path) as img:
                    if hashlib.sha256(img.tobytes()).hexdigest()!=info['pixel_hash']:
                        raise ValueError('Invalid local preview')
                runs = info.get('runs',[])
                if runs and sum(run[2] for run in runs)!=info['changed']:
                    raise ValueError('Invalid local overlay')
                p['preview'][level] = dict(src=path.relative_to(work).as_posix(),
                                           changed=info['changed'],lift=info['lift'],runs=runs)
    return data,prefix


EXTRA_CSS = """
#pin{position:absolute;pointer-events:none;border-radius:50%;border:2px solid var(--warm);
width:26px;height:26px;box-shadow:0 0 3px #000;transform:translate(-50%,-50%)}
#spotControls{display:grid;gap:8px;max-width:270px}
#spotControls nav{flex-wrap:nowrap}#spotControls button{padding:5px 9px}
#detail{border:1px solid var(--border);gap:16px}#detail p{flex:auto}
#spotIndex{font-variant-numeric:tabular-nums}#visibility{margin:4px 0;color:#a7dcd8}
#stage.showBase #candidate,#stage.showBase #divider{visibility:hidden}
#hold{touch-action:none;user-select:none}#hold:active{border-color:var(--warm)}
.magnify::after{inset:var(--ring,43px)}.magnify img{max-width:none}
#trialCaption{color:var(--warm)}#previewTools button{padding:5px 9px;touch-action:none;user-select:none}
#coverage{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);pointer-events:none}
#trialFrame.showBase #coverage{visibility:hidden}
#previewStats{font-size:12px;color:#a7dcd8}#detail{gap:12px}
#trialFrame.showBase #trialImage,#trialFrame:not(.showBase) #trialBase{visibility:hidden}
#calibration{border-top:1px solid var(--border);padding-top:15px;margin-top:18px;scroll-margin-top:16px}
#calibration .bar{gap:10px}#calibration h3{font-size:16px;margin:0}#voteStatus{color:var(--warm)}
#voteList{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
#voteList span{background:var(--surface);border-radius:5px;padding:6px 12px;font-size:13px}
#voteList b{margin-left:10px}#spotStats{color:#a7dcd8;margin-top:6px}
#defaultInfo{font-size:13px}#voteRule{max-width:72ch}
#nextPoint{color:#a7dcd8}
@media(min-width:851px) and (max-width:1100px){#spotControls{width:100%;max-width:none;grid-template-columns:1fr 1fr}}
@media(max-width:540px){#spotControls{width:100%;max-width:none}#detail{gap:7px}}
@media(max-width:480px){#detail.hasTrial .magnify{width:calc((100vw - 66px)/3);height:calc((100vw - 66px)/3)}
#detail.hasTrial .magnify::after{inset:auto;left:50%;top:50%;width:var(--circle);height:var(--circle);transform:translate(-50%,-50%)}
#detail.hasTrial figcaption{font-size:12px}}
"""

CONTROLS = """<div id="spotControls">
<nav><button id="spotPrev" aria-label="上个疑点">←</button><b id="spotIndex"></b>
<button id="spotNext" aria-label="下个疑点">→</button><button id="locate">定位</button></nav>
<p id="spotInfo"></p>
<div id="previewTools" hidden><p id="previewStats"></p><button id="localHold">按住看当前档</button>
<button id="showArea" aria-pressed="false">显示范围</button></div>
<label>此处建议 <select id="mark"><option value="">未评价</option>
<option value="keep">保留</option><option value="soften">淡化</option>
<option value="uncertain">难判断</option></select></label></div>"""

TRIAL = """<figure id="trial" hidden><div id="trialFrame" class="magnify">
<img id="trialBase" alt="当前档局部"><img id="trialImage" alt="只淡化此处的试修局部">
<canvas id="coverage" width="136" height="136" hidden aria-label="青色标出局部试淡改变的像素"></canvas>
</div><figcaption id="trialCaption">局部试淡</figcaption></figure>"""

CALIBRATION = """<section id="calibration" tabindex="-1">
<div class="bar"><h3>本轮偏好统计</h3><nav><button id="nextPoint" hidden>下一个待评疑点</button>
<button id="tryLevel" hidden>试用推荐档</button></nav></div>
<p id="voteStatus" aria-live="polite"></p>
<div id="voteList"></div><p id="voteRule"></p>
<p id="spotStats"></p></section>"""


def template():
    # Share only the static M6.5 structure. Data, interactions and labels are versioned.
    shell, sep, _ = base.PAGE.partition('<script type="application/json" id="records">')
    if not sep:
        raise ValueError('Missing M6.5 shell')
    shell = shell.replace('M6.5','M6.5.1').replace('M6.4.3','M6.5 同档')
    for marker,replacement in (
        ('</style>',EXTRA_CSS+'</style>'),
        ('<p id="spotInfo"></p>',CONTROLS),
        ('<figcaption id="spotLevel"></figcaption></figure>',
         '<figcaption id="spotLevel"></figcaption></figure>'+TRIAL),
        ('</form>','</form>'+CALIBRATION),
        ('<span id="divider"></span>','<span id="divider"></span><i id="pin" hidden></i>'),
        ('<button id="zoom">','<button id="hold">按住看对照</button><button id="zoom">'),
        ('<p id="priorMetrics" hidden></p>','<p id="visibility"></p><p id="priorMetrics"></p>'),
        ('<output id="progress">','<button id="defaultInfo"></button><output id="progress">'),
        ('● 疑似瑕疵','● 待复核位置'),
    ):
        if shell.count(marker)!=1:
            raise ValueError('Unexpected M6.5 gallery markup')
        shell = shell.replace(marker,replacement)
    return shell+sep


def generate(job, labels=None):
    work = Path(job)/'work'
    recommendation = feedback.recommend(job,labels)
    rows,prefix = review_inputs(work)
    payload = dict(rows=rows,default=recommendation['default'],status=recommendation['status'],
                   prefix=prefix,minSources=feedback.MIN_SOURCES)
    data = json.dumps(payload,ensure_ascii=False,allow_nan=False)
    safe = data.replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    script = Path(__file__).with_name('review_m651.js').read_text('utf8')
    if labels is None and recommendation['status']=='no_labels':
        name = 'review'
    else:
        name = 'review-calibrated'
    (work/(name+'-feedback.json')).write_text(
        json.dumps(recommendation,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
    target = work/(name+'.html')
    target.write_text(template()+safe+'</script>\n<script>\n'+script+'\n</script></html>','utf8')
    return target


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    parser.add_argument('--labels',type=Path)
    args = parser.parse_args()
    print(generate(args.job,args.labels))
