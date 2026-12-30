"""A local index of verified trial results. No browser storage or user preferences."""
from html import escape
from pathlib import Path

from .audit import read

LABELS = {'skin':'基础磨皮', 'recovery':'小脸提亮', 'relief':'眼下与法令纹',
          'sculpt':'明暗塑形', 'color':'局部肤色', 'finish':'综合光影', 'spots':'手选祛瑕'}
LEVELS = {'off':'关', 'light':'轻柔', 'balanced':'均衡', 'strong':'加强'}
STATES = {'candidate':'候选', 'unchanged':'沿用原片', 'failed':'失败，保留原片',
          'skip_selection':'待选人', 'skip_pose':'姿态不可靠', 'skip_detection':'未检出',
          'skip_mesh':'关键点不可靠', 'skip_mask':'蒙版不可靠'}


def explanation(decision):
    m = decision['measurements']
    reason = escape(decision['reason'])
    if not m:
        return f'<p>{reason}，未执行自动处理。</p>'
    info = [('眼距', 'eye_px'), ('皮肤亮度中位数', 'y50'), ('亮度低分位', 'y10'),
            ('亮度高分位', 'y90'), ('亮部 P97', 'y97'), ('纹理', 'texture'),
            ('色差', 'color_spread'), ('色素保护占比', 'pigment_ratio'),
            ('两侧亮度差', 'side_y'), ('两侧色差', 'side_color'),
            ('检测得分', 'detector'), ('定位得分', 'pose'), ('锚点误差比', 'anchor_ratio'),
            ('网格检出值', 'presence'), ('可用面积比', 'usable')]
    measures = '　'.join(f'{label} {m[k]:.3g}' if m[k] is not None else label+' 未知'
                         for label,k in info)
    lines = [f'<p>{reason}</p><details><summary>查看决策依据</summary><p>{measures}</p>']
    for k, level in decision['recipe']['steps'].items():
        lines.append(f'<div>{LABELS[k]} · {LEVELS[level]}　{escape(decision["reasons"][k])}</div>')
    return ''.join(lines)+'</details>'


def publish(work, index):
    def render(number, record):
        state = record['state']
        status = escape(STATES.get(state, state))
        name = escape(Path(record.get('sample', record)['source']).name)
        if state == 'failed':
            return f'<article><h2>{number:03}　{name} · {status}</h2><p>{escape(record["error"])}</p></article>'
        root = record['folder']+'/result/'
        report = read(work/root/'report.json')
        links = [('subjects.png','查看选人'), ('report.json','处理记录')]
        body = ''
        if 'trace' in report:
            body = f'<a href="{root}review.png"><img loading="lazy" src="{root}review.png" alt="原片和试修对照"></a>'
            if state == 'candidate':
                links.insert(0, ('portrait.png','原尺寸候选'))
            if 'neck.png' in record['proofs']:
                neck = report['trace'][-2]
                label = '已确认' if neck['neck_confirmed'] else '仅预览'
                links.append(('neck.png', '颈部采样 · '+label))
            if record['spot_count']:
                links.append(('spots.png','疑点位置'))
                links.extend((f'spot-{i}.png',f'点 {i}') for i in range(1, record['spot_count']+1))
            body += '<details><summary>每步强度与改动像素</summary>'
            for s in report['trace']:
                body += f'<div>{LABELS[s["stage"]]} · {LEVELS[s["level"]]}　{s["changed"]:,} px</div>'
            body += '</details>'
        if 'decision' in record:
            body += explanation(record['decision'])
        nav = ''.join(f'<a href="{root}{target}">{label}</a>' for target, label in links)
        if 'decision' in record:
            nav += f'<a href="protection/{number:03}/recipe.json">本图配方</a>'
        who = report['subject'] or '未定'
        return f'<article><h2>{number:03}　{name} · 人物 {who} · {status}</h2>{body}<nav>{nav}</nav></article>'

    cards = [(i, row) for i, row in enumerate(index['rows'], 1)]
    ordered = sorted(cards, key=lambda pair: pair[1]['state'] != 'candidate')
    count = index['counts'].get('candidate', 0)
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>镜序 · 统一试修</title>
<style>
body{font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;background:#17191b;color:#e5e9ed;margin:3vw}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(460px,100%),1fr));gap:16px;align-items:start}
article{background:#22262a;padding:16px;border:1px solid #404749;border-radius:10px;overflow-wrap:anywhere}
h1{font-size:23px}h2{font-size:15px;margin:0 0 12px}img{display:block;width:100%}
a{color:#a8e4ce;text-underline-offset:4px}nav{display:flex;gap:14px;flex-wrap:wrap}
summary{cursor:pointer}details,p{color:#bbc5c9;margin:12px 0}
</style><h1>镜序　/　M6.7 统一试修</h1>"""
    html += f'<p>{len(cards)} 条记录 · {count} 个候选　左为原片，右为试修。编号对应工程行号。</p>'
    adaptive = index.get('version') == 'M6.8'
    if adaptive:
        html = html.replace('M6.7 统一试修', 'M6.8 自适应试修').replace('镜序 · 统一试修', '镜序 · 自适应试修')
    label = '策略版本' if adaptive else '配方'
    html += f'<p><a href="recipe.json">{label}</a>　<a href="evaluation.json">批量报告</a></p>'
    html += '<main>'+''.join(render(i, row) for i, row in ordered)+'</main></html>'
    with (work/'index.html').open('x', encoding='utf8') as f:
        f.write(html)
