"""Produce and validate workbench artifacts from a single restricted portrait trial."""
from pathlib import Path

import numpy as np
from PIL import Image

import changzhao as cz
from changzhao.run import digest, execute
from . import desk_worker
from .audit import pixels, read, require
from .pipeline import legacy, previous_samples, prior_record, run, write
from .review import STATES

WORKER = Path(desk_worker.__file__)


def check_marks(marks, width, height):
    require(type(marks) is list and len(marks) <= 32, '最多添加 32 个局部调整')
    for m in marks:
        require(isinstance(m, dict) and m.keys() == {'x','y','radius','percent'}
                and all(type(v) is int for v in m.values())
                and 0 <= m['x'] < width and 0 <= m['y'] < height
                and 1 <= m['radius'] <= max(width,height) and 1 <= m['percent'] <= 100,
                '局部调整超出范围')


def check_png(path, image):
    with Image.open(path) as im:
        require(im.format == 'PNG' and np.array_equal(np.asarray(im), image), '预览像素不一致')


def identify(source, progress):
    progress('正在标注可选人物')
    skin = legacy('batch_m65')
    (folder, row), = skin.prepare_single(source, None)
    work = folder.parent
    sample = skin.freeze(folder, row, work/'selection')
    ref = row['report']
    people = [dict(id=s['id'], eligible=s['eligible']) for s in ref.get('subjects', [])]
    message = '请按图中编号选择人物' if any(s['eligible'] for s in people) else '没有可用人物'
    info = dict(state='selection', subject=ref['chosen'], people=people, message=message,
                adaptive=True, recipe=None, marks=[], decision=None, changed=0, trace=[], spot_count=0)
    return dict(job=work.parent.name, source=sample['input_sha256'], info=info,
                files={'subjects':['selection/subjects.png',digest(work/'selection/subjects.png')]})


def get_trial(job, source):
    work, samples, data = previous_samples(job)
    require(data and len(samples) == 1 and Path(samples[0]['source']) == source,
            '试修与当前原片不一致')
    doc, report = prior_record(work, data, 1)
    result = work/data['rows'][0]['folder']/'result'
    require(not doc['approval'] and not doc['inspect_neck']
            and Path(read(result.parent/'round.json')['source']) == source,
            '需要未合入人工操作的原片试修')
    return work, doc, report, result


def build(source, options, progress):
    if 'previous' in options:
        progress('正在核对原人物与保护区')
        previous = options['previous']
        _, _, old, _ = get_trial(previous, source)
        require(old['subject'] == options['subject'] and 'trace' in old, '人物已变化')
        inputs = dict(previous=previous)
    else:
        progress('正在定位人物并检查保护区')
        inputs = dict(inputs=[source], subject=options['subject'])
    job = run(**inputs, adaptive=options['adaptive'], recipe=options['recipe'], progress=progress)
    progress('正在核对逐步像素')
    work, doc, report, result = get_trial(job, source)
    ref_path = work/'protection/001/report.json'
    ref = read(ref_path)
    marks = options['marks']
    state = report['state']
    people = [dict(id=s['id'], eligible=s['eligible']) for s in ref.get('subjects', [])]
    info = dict(state=state, subject=report['subject'], people=people, message=STATES[state],
                adaptive=options['adaptive'], recipe=doc['recipe'], marks=marks,
                decision=doc.get('decision'), changed=0, trace=[], spot_count=0)
    record = dict(job=job.name, evaluation=digest(work/'evaluation.json'),
                  source=report['input_sha256'], info=info)
    paths = {'subjects': result/'subjects.png'}
    if 'trace' in report:
        progress('正在生成原尺寸对照')
        files = [ref_path, result/'layers.npz', result/'report.json']
        ticket = work/'display.json'
        write(ticket, dict(source=record['source'], ref=str(ref_path), result=str(result),
                           files={str(p):digest(p) for p in files}, marks=marks))
        folder = execute(job, 'display', WORKER, source, [str(ticket), digest(ticket)])
        require(digest(folder/'task.py') == digest(WORKER), '预览脚本不匹配')
        out = folder/'result'
        paths['original'] = out/'original.png'
        original = cz.load(source)
        check_png(paths['original'], original)
        info['spot_count'] = len(report['spot_previews'])
        with np.load(result/'layers.npz') as layers:
            stages = desk_worker.stages(original, ref, report, layers, marks)
            last = None
            for step, (rect, name, changed, frame) in zip(report['trace'], stages, strict=True):
                if changed:
                    paths[name] = out/(name+'.png')
                    check_png(paths[name], frame)
                    last = name
                if name != 'spots':
                    info['trace'].append(dict(stage=name, level=step['level'], changed=changed, image=last))
        x, y, w, h = rect
        info['rect'] = rect
        info['face'] = ref['roi_xyxy']
        info['turn'] = ref['quarter_turn']
        view = original[y:y+h, x:x+w]
        info['changed'] = int((view != frame).any(2).sum())
        view[:] = frame
        record['pixels'] = pixels(original)
        if marks:
            check_png(out/'adjusted.png', original)
            info['state'] = 'candidate' if info['changed'] else 'unchanged'
            info['message'] = STATES[info['state']]
        else:
            require(record['pixels'] == report['pixel_hash'], '试修像素校验失败')
        if info['changed']:
            paths['portrait'] = out/'adjusted.png' if marks else result/'portrait.png'
    record['files'] = {k: [p.relative_to(work).as_posix(), digest(p)] for k,p in paths.items()}
    return record


def artifact(job, record, name):
    work = cz.project.open(job)/'work'
    require(job.name == record['job'] and name in record['files'], '找不到试修文件')
    relative, sha = record['files'][name]
    path = work/relative
    require(path.resolve(strict=True) == path and path.is_relative_to(work)
            and path.suffix == '.png' and digest(path) == sha, '试修文件已变化')
    return path


def verify_candidate(job, source, record):
    require(record['info']['state'] == 'candidate' and digest(source) == record['source']
            and digest(job/'work/evaluation.json') == record['evaluation'], '原片或试修证据已变化')
    work, doc, report, result = get_trial(job, source)
    require(doc['recipe'] == record['info']['recipe'] and report['subject'] == record['info']['subject']
            and report['state'] == 'candidate', '人物或配方已变化')
    for name in record['files']:
        if name != 'portrait':
            artifact(job, record, name)
    path = artifact(job, record, 'portrait')
    with Image.open(path) as im:
        require(pixels(np.asarray(im)) == record['pixels'], '候选像素已变化')
    return path
