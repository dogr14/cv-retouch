"""Offline technical review with portable manual labels for M6.4.3."""
import argparse
from html import escape
from pathlib import Path
import importlib.util
import json
from urllib.parse import quote

spec = importlib.util.spec_from_file_location('labels642',Path(__file__).with_name('labels_m642.py'))
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)
GROUP = {'baseline':'基准组', 'holdout':'原留出组', 'selected':'指定人物'}
CHANGE = {'gain':'新增候选', 'loss':'转为跳过', 'manual':'指定人物', 'retained':'继续出候选', 'excluded':'持续跳过'}
STATE = {'candidate':'候选', 'skip_detection':'未检出', 'skip_selection':'主体待确认',
         'skip_pose':'姿态不可靠', 'skip_mesh':'网格未通过', 'skip_mask':'可用皮肤不足',
         'skip_partial':'面部不完整', 'skip_no_change':'无像素变化'}
STYLE = """
*{box-sizing:border-box}body{background:#101418;color:#eaeef0;font:16px/1.65 system-ui,"Microsoft YaHei";margin:auto;max-width:1190px;padding:1.3rem}
small,summary,output,a{color:#94dfd1}a{text-decoration-thickness:1px;text-underline-offset:4px}
h1,h2,p{margin:.35em 0}h1{font-size:clamp(24px,4vw,42px);letter-spacing:-.04em}
article,nav,aside{border:1px solid #304046;background:#182027;border-radius:14px;padding:1.1rem;margin:1.2em 0}
article[hidden]{display:none}header,nav,div,aside{display:flex;flex-wrap:wrap;gap:1rem;align-items:center}
aside{justify-content:space-around;text-align:center}aside b{display:block;font-size:1.65rem;color:#a3ecda}
header{justify-content:space-between}nav{background:#1b292e}strong{color:#ffc882}
select,textarea,button,input{font:inherit;background:#243239;border:1px solid #557077;color:inherit;border-radius:7px;padding:.35rem;max-width:100%}
textarea,select{display:block}textarea{width:100%}textarea,div,details{margin:.9em 0}button,summary{cursor:pointer}
button{background:#96e1ce;color:#112322;font-weight:600}pre,h2,code{white-space:pre-wrap;overflow-wrap:anywhere}
img{display:block;max-width:100%;max-height:60vh;margin:1rem auto;border-radius:6px}pre{font:13px/1.6 monospace}
span{background:#26353c;padding:.25em .7em;border-radius:1em}label{font-size:.93rem}
"""


def card(row,job):
    report = row['report']
    folder = row['round']
    extra = row.get('job')
    for item in (folder,extra):
        if item is not None and (Path(item).name != item or item in ('.','..','')):
            raise ValueError('Invalid round or job path')
    root = ('../../'+quote(extra)+'/work/' if extra else '') + quote(folder)+'/result/'
    key = (extra+'/' if extra else '')+folder
    group, change, state = (row[k] for k in ('group','change','state'))
    candidate = state=='candidate'
    yield (f'<article data-group="{group}" data-change="{change}" data-round="{escape(key)}" '
           f'data-hash="{row["input_sha256"]}" data-state="{"candidate" if candidate else "skip"}">')
    yield f'<small>{GROUP[group]}　/　{escape(folder)}　/　{CHANGE[change]}</small>'
    yield f'<header><h2>{escape(row["source"])}</h2><span>{STATE.get(state,escape(state))}</span></header>'
    yield f'<p>检测框 {len(report["subjects"])}　选中编号 {report["chosen"] or "—"}　'
    yield f'网格 {escape(report.get("mesh",dict(reason="未执行"))["reason"])}</p>'
    def image(file,alt):
        return f'<a href="{root}{file}.png" target="_blank"><img loading="lazy" src="{root}{file}.png" alt="{alt}"></a>'
    if candidate:
        yield image('review','原片、保护与处理区、候选')
        if 'paired' in row:
            previous = row['paired']['before']
            yield (f'<p>同一裁片内，落在本版五官和细节保护区的变动像素　'
                   f'M6.4.2　{previous["union"]:,}　→　M6.4.3　0</p>')
        m = row['metrics']
        yield (f'<p>变动 {row["changed"]:,} 像素　保护区变动 {m["protected_changes"]}　'
               f'通道差 P95 / 最大值　{m["p95_delta"]} / {row["max_delta"]}</p>')
        yield f'<p><a href="{root}inspection.png" target="_blank">原像素四联图 · 差异放大 16 倍</a>　'
        yield f'<a href="{root}portrait.png" target="_blank">完整候选</a>　<a href="{root}allowed.png" target="_blank">允许区域</a></p>'
    elif 'masks' in report:
        yield image('guards','保护与剩余皮肤区域')
    if candidate or 'masks' in report:
        yield '<details><summary>查看全图与人物编号</summary>'+image('subjects','编号图')+'</details>'
    else:
        yield image('subjects','编号图')
    if not extra and len(report['subjects'])>1:
        ids = [s['id'] for s in report['subjects'] if s['eligible']]
        if ids:
            yield '<details><summary>单独试修某人 · 在 cv-retouch 目录执行</summary><pre>'
            for number in ids:
                yield escape(f"& local/env/.venv/Scripts/python.exe -I -B -X utf8 examples/select_m643.py 'local/projects/{job.name}' '{folder}' {number}")
            yield '</pre></details>'
    # Reuse the same visibility, occlusion and judgment choices as the preceding study.
    yield '<details><summary>查看检测与保护诊断</summary><pre>'+escape(json.dumps(report,indent=2,ensure_ascii=False))+'</pre></details><div>'
    labels = list(ui.card(dict(row,group='baseline',change='new')))
    yield from labels[next(i for i,s in enumerate(labels) if 'name="visibility"' in s):]


def generate(job):
    work = job/'work'
    data = json.loads((work/'evaluation.json').read_text('utf8'))
    if not data['ok']:
        raise ValueError('Audit not passed')
    rows = data['rows']
    paired = work/'comparison.json'
    if paired.is_file():
        matches = {r['source']:r for r in json.loads(paired.read_text('utf8'))['rows']}
        for row in rows:
            if row['change']=='retained':
                row['paired'] = matches[row['source']]
    yield '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    yield '<title>M6.4.3 人像保护复核</title><style>'+STYLE+'</style><body><small>CV RETOUCH　 /　 M6.4.3</small>'
    yield '<h1>人脸保护与试修复核</h1><aside>'
    for key,label in GROUP.items():
        items = [r for r in rows if r['group']==key]
        if items:
            yield f'<section><b>{sum(r["state"]=="candidate" for r in items)} / {len(items)}</b>{label}候选</section>'
    yield f'<section><b>{data["summary"]["replays"]}</b>重放一致</section></aside>'
    yield '<p>三联图从左到右为原片、保护与处理范围、候选。<b style="color:#80b6ff">蓝色</b>为五官保护，<strong>橙色</strong>为细节保护，<b style="color:#5fe0b1">绿色</b>为有处理权重的皮肤。点击图像可放大。</p>'
    yield '<p>编号框可能重复或误检。指定试修与自动组分开统计。人工标注保存在当前页面，关闭前请导出。</p><form autocomplete="off"><nav>'
    for key,title,options in [('group','分组',GROUP),('change','变化',CHANGE),('state','结果',{'candidate':'候选','skip':'跳过'}),('progress','进度',{'pending':'待完成','done':'已完成'})]:
        yield ui.select(key,title,options,'全部')
    yield '<output></output><button type="button" id="save">导出标注 JSON</button><label>导入标注 <input type="file" id="load" accept=".json"></label></nav>'
    for row in sorted(rows,key=lambda r:list(CHANGE).index(r['change'])):
        yield from card(row,job)
    yield '</form><script>'+ui.SCRIPT.replace('M6.4.2','M6.4.3').replace('m642-human','m643-human')+'</script></body></html>'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    job = parser.parse_args().job.resolve()
    (job/'work/labels.html').write_text('\n'.join(generate(job)), 'utf8')
