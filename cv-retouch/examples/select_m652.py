"""Prepare a local selection gallery or apply verified M6.5.1 spot decisions."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil

import cv2 as cv
import changzhao as cz
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


feedback = module('feedback_m651')
prior = module('spot_review_m651')
audit = module('audit_m652')
require,read,write = feedback.require, feedback.read, prior.write
LEVELS = feedback.LEVELS


def context(review):
    review = cz.project.open(review)
    if (review/'work/queue.json').is_file():
        queue = read(review/'work/queue.json')
        review = cz.project.open(Path(queue['review']))
        require(queue.get('version')=='M6.5.2' and
                digest(review/'work/preview-audit.json')==queue['audit_sha256'],'试修入口与预览不匹配')
    work = review/'work'
    manifest = work/'preview-audit.json'
    previews = read(manifest)
    source = cz.project.open(Path(previews['source']))
    evaluation = read(work/'evaluation.json')
    cohort = read(source/'work/cohort.json')
    key = digest(work/'evaluation.json')
    require(previews['ok'] is True and evaluation['ok'] is True and
            previews['evaluation_sha256']==key==digest(source/'work/evaluation.json') and
            digest(work/'preview.py')==previews['worker'] and
            digest(source/'work/skin.py')==cohort['script_sha256']==evaluation['summary']['worker'],
            '审片工程与源工程的验收记录不一致')
    records = {}
    for i,(row,sample) in enumerate(zip(evaluation['rows'],cohort['samples'],strict=True),1):
        name = row['round']
        require(name==f'{i:03d}-skin{i}' and row['report']['version']=='M6.5.1'
                and row['state']==row['report']['state'] and row['input_sha256']==sample['input_sha256']
                and row['report']['chosen']==sample['subject'],'人物或轮次不匹配')
        if row['state']=='candidate':
            expected = {str(k) for k,p in enumerate(row['report']['spots']['points']) if not p['applied']}
            actual = previews['previews'].get(name,{}).get('points',{})
            require(expected==set(actual),'缺少局部预览')
        records[name] = (row,sample)
    require(records,'没有审片记录')
    return dict(review=review,source=source,records=records,previews=previews,
                audit_sha256=digest(manifest),evaluation_sha256=key,worker=cohort['script_sha256'])


def decide(row,label):
    """Return one-based point IDs for a trial, honoring whole-photo vetoes."""
    if row['state']!='candidate' or label['preference'] in ('original','none'):
        return None
    points = row['report']['spots']['points']
    ids = [i for i,(point,mark) in enumerate(zip(points,label['spots'],strict=True),1)
           if mark=='soften' and not point['applied']]
    if not ids:
        return None
    levels = [label['preference']] if label['preference'] else list(LEVELS)
    return dict(round=row['round'],points=ids,levels=levels)


def selection(ctx,payload):
    records = ctx['records']
    require('draft' not in payload,'草稿仅供继续审片。请先在审片页核对并导出试修单。')
    require(set(payload)<= {'version','labels','selection'},'试修文件包含未知字段')
    require(payload.get('version')=='M6.5.1' and isinstance(payload.get('labels'),list)
            and len(payload['labels'])==len(records),'标注版本或记录数量不匹配')
    indexed = {}
    for label in payload['labels']:
        name = label.get('round') if isinstance(label,dict) else None
        require(isinstance(name,str) and name in records and name not in indexed,'轮次重复或不匹配')
        feedback.verify(records[name][0],label,'M6.5.1')
        indexed[name] = label
    items = []
    for name,(row,_) in records.items():
        item = decide(row,indexed[name])
        if item:
            items.append(item)
    if 'selection' in payload:
        expected = dict(version='M6.5.2',audit_sha256=ctx['audit_sha256'],items=items)
        require(json.dumps(payload['selection'],sort_keys=True)==json.dumps(expected,sort_keys=True),
                '试修单与当前预览或标注不匹配')
    return items


def verification_items(ctx):
    # Coverage tests have no human decisions and cannot request a saved image.
    items = []
    for name,(row,_) in ctx['records'].items():
        face = ctx['previews']['previews'].get(name)
        if face:
            ids = sorted(int(k)+1 for k in face['points'])
            if ids:
                items.append(dict(round=name,points=ids,levels=list(LEVELS)))
    return items


def ticket_for(ctx,item,mode):
    name = item['round']
    row,sample = ctx['records'][name]
    report = row['report']
    scene = ctx['source']/'work'/name
    work = ctx['review']/'work'
    require(prior.audit.audit_row(scene,sample,ctx['worker'])==row,'源候选的像素或保护区发生变化')
    view = ctx['previews']['previews'][name]
    require(re.fullmatch(r'\d+-point\d+',view['round']),'预览轮次无效')
    folder = work/view['round']
    require(folder.resolve().parent==work,'预览目录不匹配')
    old = read(folder/'round.json')
    proof = Path(old['args'][0])
    require(proof.resolve().parent==work and read(proof)['round']==name,'预览来源不匹配')
    checked = prior.verify_round(folder,proof,row,ctx['previews']['worker'])
    require({str(i):v for i,v in checked.items()}==view['points'],'局部预览与验收记录不匹配')
    guard = Path(sample['evidence']).parent/'guards.npz'
    u,v,_,_ = report['patch_xyxy']
    levels = []
    for level in item['levels']:
        tiles = []
        occupied = set()
        for i,preview in checked.items():
            p = report['spots']['points'][i]
            x,y = p['x']+u,p['y']+v
            tile = preview['levels'][level]
            for dx,dy,width in tile['runs']:
                for offset in range(width):
                    coord = x+dx+offset,y+dy
                    require(coord not in occupied,'两个疑点的实际改动范围重叠')
                    occupied.add(coord)
            if i+1 in item['points']:
                tiles.append(dict(tile,index=i+1,x=x,y=y,left=x-preview['x'],top=y-preview['y'],
                                  file=str(folder/'result'/tile['file'])))
        require([t['index'] for t in tiles]==item['points'] and tiles,'选中的疑点没有对应预览')
        levels.append(dict(level=level,base=str(scene/'result'/(level+'.png')),
                           native=str(scene/'result'/('portrait_'+level+'.png')),
                           base_hash=report['levels'][level]['pixel_hash'],tiles=tiles))
    return dict(mode=mode,round=name,source=row['source'],chosen=report['chosen'],
                input_sha256=row['input_sha256'],original=str(scene/'result/original.png'),
                guards=str(guard),guards_sha256=digest(guard),
                roi_xyxy=report['roi_xyxy'],quarter_turn=report['quarter_turn'],levels=levels)


def run_jobs(job,requests):
    """Run frozen tickets, independently check every output, repeat the first."""
    work = job/'work'
    script = work/'selective.py'
    shutil.copyfile(Path(__file__).with_name('worker_m652.py'),script)
    frozen = digest(script)
    results = []
    first = None
    for number,(src,plan) in enumerate(requests,1):
        path = work/f'ticket-{number:03d}.json'
        write(path,plan)
        sha = digest(path)
        require(digest(script)==frozen and digest(Path(src))==plan['input_sha256'],'试修脚本或原片发生变化')
        folder = execute(job,'select'+str(number),script,src,[str(path),sha])
        checked = audit.verify(folder,path,frozen,sha)
        results.append(dict(round=plan['round'],folder=folder.name,source=plan['source'],
                            chosen=plan['chosen'],ticket=path.name,sha256=sha,results=checked))
        if first is None:
            first = folder,path,sha
    if first is not None:
        folder,path,sha = first
        previous = read(folder/'round.json')
        replay = execute(job,'repeat',folder/'task.py',previous['source'],previous['args'],previous)
        require(audit.verify(replay,path,frozen,sha)==results[0]['results'],'重放结果不一致')
    return dict(worker=frozen,rows=results,replay=results[0]['round'] if first else None)


def process(ctx,items,mode,labels_sha=None):
    if not items:
        print('没有可执行的局部试修，未创建图片。')
        return None
    require(mode in ('apply','verify') and (mode=='verify' or labels_sha),'缺少标注文件')
    # Verify the entire selection before creating any trial portraits.
    requests = [(ctx['records'][item['round']][1]['source'],ticket_for(ctx,item,mode)) for item in items]
    require(digest(ctx['review']/'work/preview-audit.json')==ctx['audit_sha256'],'预览验收记录发生变化')
    job = cz.project.create('M652-select' if mode=='apply' else 'M652-check')
    print('Job',job,flush=True)
    meta = dict(mode=mode,review=str(ctx['review']),audit_sha256=ctx['audit_sha256'],
                evaluation_sha256=ctx['evaluation_sha256'],labels_sha256=labels_sha,items=items)
    write(job/'work/plan.json',meta)
    result = run_jobs(job,requests)
    trials = [t for row in result['rows'] for t in row['results']]
    summary = dict(faces=len(items),spots=sum(len(i['points']) for i in items),checks=len(trials),
                   portraits=sum(mode=='apply' and t['changed']>0 for t in trials),
                   protected_changes=0,unapproved_changes=0)
    write(job/'work/evaluation.json',dict(ok=True,mode=mode,summary=summary,**result))
    print(summary,flush=True)
    if mode=='apply':
        return module('review_m652').results(job,result)
    return job/'work/evaluation.json'


def main():
    cv.setNumThreads(2)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('review',type=Path,help='M6.5.1 spot review project')
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--prepare',action='store_true',help='Create a fresh gallery and desktop launcher')
    actions.add_argument('--verify',action='store_true',help='Check in memory, with no selected portraits')
    actions.add_argument('--labels',type=Path,help='Apply an explicit selection or exported M6.5.1 labels')
    actions.add_argument('--pick',action='store_true',help='Choose a local JSON file and open the results')
    parser.add_argument('--plan-only',action='store_true')
    parser.add_argument('--open',action='store_true',help='Open the new local page')
    args = parser.parse_args()
    if args.plan_only and args.labels is None:
        parser.error('--plan-only requires --labels')
    ctx = context(args.review)
    if args.prepare:
        output = module('review_m652').prepare(ctx)
    elif args.verify:
        output = process(ctx,verification_items(ctx),'verify')
    else:
        path = args.labels
        if args.pick:
            from tkinter import filedialog
            file = filedialog.askopenfilename(title='选择试修单或标注文件',filetypes=[('JSON','*.json')])
            if not file:
                return
            path = Path(file)
        checksum = digest(path)
        items = selection(ctx,read(path))
        require(digest(path)==checksum,'读取时标注发生变化')
        print(json.dumps(items,ensure_ascii=False,indent=2),flush=True)
        if args.plan_only:
            return
        output = process(ctx,items,'apply',checksum)
    if output:
        print(output,flush=True)
        if args.pick or args.open and output.suffix=='.html':
            os.startfile(output)
    elif args.pick or args.open:
        from tkinter import messagebox
        messagebox.showinfo('试修单为空','没有符合条件的“淡化”标注，未生成图片。')


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,TypeError,KeyError,IndexError) as error:
        raise SystemExit(f'无法完成试修。{error}') from error
