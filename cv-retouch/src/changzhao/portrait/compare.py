"""Pair a verified M6.8 trial with the same subjects processed at all-balanced M6.7."""
import argparse
from collections import Counter
from html import escape
from pathlib import Path

import numpy as np

import changzhao as cz
from . import adaptive
from .audit import read, require
from .pipeline import planner_policy, previous_samples, prior_record, write
from .recipe import STEPS
from .review import explanation, STATES


BALANCED = dict(version='M6.7', steps=dict.fromkeys(STEPS, 'balanced'))


def match(left, right):
    fields = ('input_sha256', 'subject', 'state', 'sha256')
    require(all(left[k] == right[k] for k in fields), 'Different photo, subject or protection')


def delta(result, report):
    x, y, r, b = report['patch']
    total = np.zeros((b-y, r-x, 3), dtype='i2')
    with np.load(result/'layers.npz') as layers:
        for name in layers.files:
            total += layers[name]
    require(int(total.any(2).sum()) == report['changed'], 'Different change count')
    return total


def summarize(rows):
    pairs = [r for r in rows if 'different_pixels' in r]
    smaller, larger = [], []
    for row in pairs:
        change = row['adaptive']['changed'] - row['balanced']['changed']
        if change < 0:
            smaller.append(row['number'])
        elif change > 0:
            larger.append(row['number'])
    return dict(pairs=len(pairs), smaller=smaller, larger=larger,
                equal=len(pairs)-len(smaller)-len(larger))


def inspect(work, index, number, sample):
    doc, report = prior_record(work, index, number)
    row = index['rows'][number-1]
    folder = work/'protection'/f'{number:03}'
    source = Path(sample['source'])
    result = work/row['folder']/'result'
    meta = read(folder/'evidence.json')
    match(sample, dict(meta, sha256=doc['evidence']))
    require(not doc['approval'] and row['state'] == report['state']
            and source == Path(read(result.parent/'round.json')['source']),
            'Expected an unapproved trial with its original inputs')
    if index['version'] == 'M6.8':
        decision = adaptive.decide(adaptive.analyze(source, folder), meta['state'])
        require(decision == doc['decision'], 'Decision could not be reproduced')
    else:
        require(doc['recipe'] == BALANCED, 'Expected an all-balanced trial')
    stats = dict(state=report['state'], changed=report.get('changed', 0),
                 maximum=report.get('max_total', 0), result=str(result))
    shift = None
    if meta['state'] == 'candidate':
        shift = delta(result, report)
        stats['absolute_rgb'] = int(np.abs(shift).sum())
    return stats, report.get('patch'), shift


def compare(adaptive_job, balanced_job):
    a, samples, trial = previous_samples(adaptive_job)
    b, baseline, fixed = previous_samples(balanced_job)
    require(trial and fixed and trial['version'] == 'M6.8' and fixed['version'] == 'M6.7'
            and fixed['worker'] == trial['worker'] and len(samples) == len(baseline) > 0,
            'Expected matched M6.8 and M6.7 batches')
    require(read(b/'recipe.json') == BALANCED, 'Expected all six stages balanced')
    policy = planner_policy()
    require(policy['planner'] == trial['planner'] and read(a/'recipe.json') == policy,
            'Policy version changed')
    rows = []
    for i, sample in enumerate(samples, 1):
        match(sample, baseline[i-1])
        auto, area, left = inspect(a, trial, i, sample)
        base, other, right = inspect(b, fixed, i, baseline[i-1])
        require(area == other, 'Different working regions')
        row = dict(number=i, source=sample['source'], subject=sample['subject'],
                   input_sha256=sample['input_sha256'], evidence=sample['sha256'],
                   adaptive=auto, balanced=base, decision=trial['rows'][i-1]['decision'])
        if area is not None:
            row['different_pixels'] = int((left != right).any(2).sum())
        rows.append(row)
        print(i, auto['state'], flush=True)
    report = dict(policy=adaptive.POLICY, worker=trial['worker'], planner=trial['planner'],
                  adaptive=str(a), balanced=str(b), rows=rows,
                  actions=dict(Counter(r['decision']['action'] for r in rows)), scope=summarize(rows),
                  photos=len({r['input_sha256'] for r in rows}))
    work = cz.project.create('M68-compare')/'work'
    write(work/'comparison.json', report)
    publish(work, report)
    return work


def card(row):
    number = f"{row['number']:03}"
    name = escape(Path(row['source']).name)
    a, b = row['adaptive'], row['balanced']
    state = escape(STATES[a['state']])
    who = row['subject'] or '未定'
    html = f'<article id="r{number}"><h2>{number}　{name} · 人物 {who} · {state}</h2>'
    if 'different_pixels' in row:
        html += '<div class="strip">'
        for label, record, side in [('原片', b, 'left'), ('全均衡', b, 'right'), ('自适应', a, 'right')]:
            folder = Path(record['result']).as_uri()
            target = Path(row['source']).as_uri()
            if side == 'right' and record['state'] == 'candidate':
                target = folder+'/portrait.png'
            html += (f'<a href="{target}">{label}<span><img loading="lazy" class="{side}" '
                     f'alt="{label}" src="{folder}/review.png"></span></a>')
        html += ('</div><p>相对原片改动　'
                 f'全均衡 {b["changed"]:,} 像素 · 自适应 {a["changed"]:,} 像素　'
                 f'两版差异 {row["different_pixels"]:,} 像素</p>')
    html += explanation(row['decision'])
    return html+'<a href="#top">回到目录 ↑</a></article>'


def publish(work, report):
    rows = report['rows']
    visual = [r for r in rows if 'different_pixels' in r]
    skipped = [r for r in rows if 'different_pixels' not in r]
    count = sum(r['adaptive']['state'] == 'candidate' for r in visual)
    scope = report['scope']
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>镜序 · 全均衡与自适应</title>
<style>
body{font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;background:#17191b;color:#e5e9ed;margin:3vw}
main{max-width:1320px;margin:auto}h1{font-size:23px}h2{font-size:16px;margin:0 0 10px}
article{padding:16px;background:#22262a;border:1px solid #404749;border-radius:10px;
margin:16px 0;overflow-wrap:anywhere;scroll-margin:12px}
nav,.strip{display:flex;gap:10px}nav{flex-wrap:wrap}nav a{padding:3px 6px}
.strip a{flex:1;min-width:0;text-align:center}span{display:block;overflow:hidden;margin-top:6px}
img{display:block;width:200%}.right{transform:translateX(-50%)}
a{color:#a8e4ce;text-underline-offset:4px}summary{cursor:pointer}details,p{color:#bbc5c9;margin:12px 0}
@media(max-width:620px){.strip{flex-direction:column}article{padding:10px}}
</style><main id="top"><h1>镜序　/　全均衡与自适应</h1>"""
    html += (f'<p>{report["photos"]} 张原片 · {len(rows)} 条记录 · {len(visual)} 条可比 · '
             f'自适应生成 {count} 个候选，沿用原片 {len(visual)-count} 条 · 上游跳过 {len(skipped)} 条</p>'
             f'<p>与全均衡相比，自适应改动的像素更少 {len(scope["smaller"])} 条，'
             f'更多 {len(scope["larger"])} 条，相同 {scope["equal"]} 条。'
             '像素数只反映改动范围。点图查看原尺寸。</p>'
             '<nav><a href="comparison.json">逐图数据</a>')
    for k, text in [('balanced', '全均衡记录'), ('adaptive', '自适应记录')]:
        html += f'<a href="{Path(report[k]).as_uri()}/index.html">{text}</a>'
    html += '</nav><nav>'
    for row in visual:
        n = f"{row['number']:03}"
        mark = ' ↑' if row['number'] in scope['larger'] else ''
        html += f'<a href="#r{n}">{n}{mark}</a>'
    if skipped:
        html += '<a href="#skipped">跳过记录</a>'
    if scope['larger']:
        html += '　↑ 改动像素更多'
    html += '</nav>'+''.join(map(card, visual))
    if skipped:
        html += '<h2 id="skipped">上游跳过</h2>'+''.join(map(card, skipped))
    with (work/'index.html').open('x', encoding='utf8') as f:
        f.write(html+'</main></html>')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adaptive', type=Path, required=True)
    parser.add_argument('--balanced', type=Path, required=True)
    args = parser.parse_args()
    work = compare(args.adaptive, args.balanced)
    print(work/'index.html')


if __name__ == '__main__':
    main()
