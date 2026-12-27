"""Offline confirmation queue and side-by-side results for selective repair."""
import html
import importlib.util
import json
import os
from pathlib import Path
from urllib.parse import quote

from PIL import Image
import changzhao as cz


spec = importlib.util.spec_from_file_location('review_m651',Path(__file__).with_name('review_m651.py'))
gallery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gallery)


def link(path, start):
    return quote(Path(os.path.relpath(path,start)).as_posix(),safe='/')


def prepare(ctx):
    source = ctx['review']/'work'
    rows,_ = gallery.review_inputs(source)
    job = cz.project.create('M652-review')
    work = job/'work'
    faces,blank = [],[]
    for row in rows:
        name = row['round']
        report = ctx['records'][name][0]['report']
        blank.append(dict(**{k:row[k] for k in ('round','input_sha256','group','state','chosen','proof')},
                          rating=dict(light=None,balanced=None,strong=None),preference=None,
                          decision=None,note='',spots=[None]*len(row['points'])))
        points = []
        for index,p in enumerate(row['points']):
            if not p.get('preview') or p['applied']:
                continue
            trial = p['preview']
            for level in gallery.feedback.LEVELS:
                trial[level]['src'] = link(source/trial[level]['src'],work)
            points.append(dict(index=index,x=p['x'],y=p['y'],radius=p['radius'],preview=trial))
        if points:
            location = ctx['source']/'work'/name/'result'
            with Image.open(location/'original.png') as crop:
                width,height = crop.size
            faces.append(dict(round=name,source=row['source'],subject=report['chosen'],points=points,
                              root=link(location,work)+'/',width=width,height=height))
    data = dict(faces=faces,blank=blank,audit=ctx['audit_sha256'])
    safe = json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    page = Path(__file__).with_name('review_m652.html').read_text('utf8')
    (work/'review.html').write_text(page.replace('__REVIEW_DATA__',safe),encoding='utf8')
    queue = dict(version='M6.5.2',review=str(ctx['review']),audit_sha256=ctx['audit_sha256'])
    (work/'queue.json').write_text(json.dumps(queue,ensure_ascii=False,indent=2),'utf8')
    cmd = r'''@echo off
setlocal
cd /d "%~dp0..\..\..\.."
if errorlevel 1 exit /b 1
if "%~1"=="" (
  "local\env\.venv\Scripts\python.exe" -I -B -X utf8 "examples\select_m652.py" "%~dp0.." --pick
) else (
  "local\env\.venv\Scripts\python.exe" -I -B -X utf8 "examples\select_m652.py" "%~dp0.." --labels "%~f1" --open
)
if errorlevel 1 pause
'''
    (work/'apply.cmd').write_text(cmd,encoding='ascii')
    return work/'review.html'


RESULTS = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>局部试修结果 · M6.5.2</title>
<style>
body{max-width:1040px;margin:auto;padding:28px 18px;background:#111619;color:#e9edee;font:15px/1.6 "Microsoft YaHei",sans-serif}
small,a{color:#9fded2}h1{margin:.2em 0}article{margin:24px 0;background:#1c2327;padding:18px;border-radius:10px}
h2{font-size:18px;overflow-wrap:anywhere;margin:0 0 12px}nav,.patch{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
nav{justify-content:space-between}p{color:#b7c3c5}figure{margin:0;text-align:center}
.patch{margin-top:14px;border-top:1px solid #394549;padding-top:14px}
.tile{width:124px;height:124px;overflow:hidden;position:relative}
img{position:absolute;top:50%;left:50%;transform-origin:0 0;image-rendering:pixelated}
</style><small>CV RETOUCH　 /　 M6.5.2</small>
<h1>局部试修结果</h1><p>已核对选中的像素和原图方向。左右对照来自同一档位。试修结果保存在新工程中，尚未选为成片。</p>"""


def results(job,result):
    work = job/'work'
    page = [RESULTS]
    names = {'light':'轻柔','balanced':'均衡','strong':'加强'}
    for row in result['rows']:
        ticket = json.loads((work/row['ticket']).read_text('utf8'))
        folder = work/row['folder']/'result'
        for item,t in zip(ticket['levels'],row['results'],strict=True):
            level = item['level']
            title = f"{html.escape(row['source'])} · 人物 {row['chosen']} · {names[level]}"
            page.append(f'<article><h2>{title}</h2>')
            if not t['changed']:
                page.append('<p>所选位置在此档位没有像素变化，未另存副本。</p></article>')
                continue
            page.append(f"""<nav><span>共 {t['changed']} 像素有变化，额外提亮最多 {t['max_lift']} 级</span>
<a href="{link(folder/('portrait_'+level+'.png'),work)}" target="_blank">查看全尺寸试修</a></nav>""")
            for point in item['tiles']:
                x,y = point['x'],point['y']
                page.append('<div class="patch">')
                for label,path in [('试修前',item['base']),('试修后',folder/(level+'.png'))]:
                    transform = f'scale(3) translate({-x-.5}px,{-y-.5}px)'
                    page.append(f'<figure><div class="tile"><img alt="{label}" src="{link(path,work)}" '
                                f'style="transform:{transform}"></div>{label}</figure>')
                page.append(f"""<span>疑点 {point['index']}　·　{point['changed']} 像素</span></div>""")
            page.append('</article>')
    target = work/'results.html'
    target.write_text(''.join(page)+'</html>',encoding='utf8')
    return target
