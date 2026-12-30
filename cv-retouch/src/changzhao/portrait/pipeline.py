"""Local fixed and adaptive portrait trials. Only audited results enter the candidate list."""
import ast
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path

import changzhao as cz
from changzhao.run import digest, execute

from . import adaptive as planner
from .audit import check_evidence, read, require, verify
from .recipe import validate_recipe
from .review import publish

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXAMPLES = ROOT/'examples'
TRIAL = ROOT/'config/portrait_m67_trial.json'
PLANNER = HERE/'adaptive.py'


def planner_source():
    # A fresh Git checkout on Windows may change only the line endings.
    return PLANNER.read_text('utf8').encode('utf8')


def planner_policy():
    return dict(version='M6.8', policy=planner.POLICY,
                planner=hashlib.sha256(planner_source()).hexdigest())


def legacy(name):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def functions(path, names):
    source = path.read_text('utf8')
    found = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
    return '\n\n'.join(ast.get_source_segment(source, found[k]) for k in names)


def assemble():
    # The original skin kernels refer to one another in the same module.
    # Bundle their exact sources once so replays do not look up mutable modules.
    parts = [(EXAMPLES/(name+'.py')).read_text('utf8') for name in
             ('spots_m651', 'dodge_m65', 'skin_m65', 'tone_m651', 'structure_m66',
              'recovery_m661', 'spots_m662')]
    parts.extend([functions(EXAMPLES/'worker_m65.py', ('load_protection', 'read_face')),
                  functions(EXAMPLES/'worker_m666.py', ('neck_scores',)),
                  'detect_shadows = spot_correction'])
    parts.extend((HERE/(name+'.py')).read_text('utf8') for name in
                 ('relief_m663', 'sculpt_m664', 'chroma_m665', 'finish_m666', 'recipe', 'worker'))
    code = '\n\n'.join(parts)
    compile(code, 'portrait.py', 'exec')
    return code


def write(path, data):
    with path.open('x', encoding='utf8') as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)


def previous_samples(job):
    work = cz.project.open(job)/'work'
    data = read(work/'evaluation.json')
    if data.get('version') in ('M6.7', 'M6.8'):
        require(data['ok'] and digest(work/'portrait.py') == data['worker']
                and digest(work/'recipe.json') == data['recipe_hash'], 'Unverified portrait project')
        if data['version'] == 'M6.8':
            require(digest(work/'adaptive.py') == data['planner'], 'Changed adaptive policy')
        return work, [row['sample'] for row in data['rows']], data
    _, pairs = legacy('batch_m662').source_rows(work.parent)
    return work, [s for _, s in pairs], None


def prior_record(work, previous, number):
    row = previous['rows'][number-1]
    folder = (work/row['folder']).resolve(strict=True)
    ticket = work/'protection'/f'{number:03}'/'ticket.json'
    require(folder.parent == work and digest(folder/'result/report.json') == row['report']
            and digest(ticket) == row['ticket'], 'Review changed')
    require(proof_hashes(folder) == row['proofs'], 'Review images changed')
    report = verify(folder, ticket, row['ticket'], previous['worker'])
    doc = read(ticket)
    if previous['version'] == 'M6.8':
        require(doc['decision'] == row['decision'] and doc['recipe'] == row['decision']['recipe']
                and read(ticket.parent/'recipe.json') == doc['recipe'], 'Decision changed')
    return doc, report


def proof_hashes(folder):
    return {p.name: digest(p) for p in sorted((folder/'result').glob('*.png'))
            if p.name != 'portrait.png'}


def approve(doc, report, neck, ids):
    require(report['state'] in ('candidate', 'unchanged'), 'Skipped portraits cannot be approved')
    require(not doc['approval'].get('ids'), 'Use the original preview to change a spot selection')
    approval = dict(doc['approval'])
    if neck:
        info = report['trace'][-2]['neck']
        require(not ids and info['reason'] == 'matched' and doc['inspect_neck']
                and 'neck' not in approval, 'Review a matched neck before confirming it separately')
        approval['neck'] = info
    elif ids:
        previews = report['spot_previews']
        require(len(set(ids)) == len(ids) and all(type(i) is int and 1 <= i <= len(previews) for i in ids),
                'Unknown or duplicate spot ID')
        approval.update(ids=ids, previews=previews, before=report['trace'][-1]['before'])
    else:
        raise ValueError('Specify neck or spot selection')
    return approval


def run(*, inputs=(), subject=None, previous=None, replay=None, review=None, row=None,
        recipe=None, inspect_neck=False, neck=False, spots=None, adaptive=False, progress=None):
    require(sum(map(bool, (inputs, previous, replay, review))) == 1, 'Choose one input mode')
    require(subject is None or (len(inputs) == 1 and type(subject) is int and subject > 0),
            'Subject applies to one source only')
    require(not (review or replay) or (recipe is None and not inspect_neck and not adaptive),
            'Use the saved recipe')
    require(not adaptive or recipe is None, 'Choose either adaptive or a fixed recipe')
    require(bool(review) == bool(neck or spots) and not (neck and spots)
            and (not review or row is not None), 'Confirm one reviewed operation on one row')
    require(not inputs or row is None, 'Row only applies to a project')
    saved = None
    if inputs:
        samples = [Path(path).resolve() for path in inputs]
    else:
        old, samples, saved = previous_samples(previous or replay or review)
        require(not (review or replay) or saved is not None, 'Expected M6.7 or M6.8 for review or replay')
    numbers = range(1, len(samples)+1)
    if row is not None:
        require(type(row) is int and row in numbers, 'Unknown row')
        numbers = [row]
    require(len(numbers), 'Empty batch')
    if replay or review:
        adaptive = saved['version'] == 'M6.8'
        recipe = read(old/'recipe.json')
    if adaptive:
        policy = planner_policy()
        if replay or review:
            require(recipe == policy and saved['planner'] == policy['planner'], 'Policy version changed')
    else:
        policy = validate_recipe(read(TRIAL) if recipe is None else recipe)
        require(not inspect_neck or policy['steps']['finish'] != 'off', 'Neck inspection needs finish')
    job = cz.project.create('M68-adaptive' if adaptive else 'M67-portrait')
    work = job/'work'
    print('Trial', job, flush=True)
    (work/'protection').mkdir()
    script = work/'portrait.py'
    script.write_text(assemble(), encoding='utf8')
    worker = digest(script)
    if replay or review:
        require(worker == saved['worker'], 'Worker version changed. Rebuild a preview with --previous.')
    write(work/'recipe.json', policy)
    index = dict(version=policy['version'], worker=worker, recipe_hash=digest(work/'recipe.json'), rows=[])
    if adaptive:
        (work/'adaptive.py').write_bytes(planner_source())
        index['planner'] = digest(work/'adaptive.py')
        require(index['planner'] == policy['planner'], 'Planner changed during startup')
    skin = legacy('batch_m65')
    freeze = legacy('batch_m651').freeze
    for i, number in enumerate(numbers, 1):
        dest = work/'protection'/f'{i:03}'
        source = samples[number-1] if inputs else Path(samples[number-1]['source'])
        record = dict(source=str(source), input_row=number, state='failed', fallback='original')
        try:
            if inputs:
                require(source.is_file(), 'Missing input file')
                (folder, item), = skin.prepare_single(source, subject)
                sample = skin.freeze(folder, item, dest)
            else:
                sample = freeze(old, samples[number-1], f'{number:03}', dest)
            approval, inspect, extra = {}, inspect_neck, {}
            if progress:
                progress('正在分析亮度、纹理与妆色' if adaptive else '正在准备固定配方')
            recipe = policy
            if adaptive:
                require(planner_policy() == policy, 'Planner changed during trial')
                measurements = planner.analyze(source, dest)
                decision = planner.decide(measurements, sample['state'])
                extra['decision'] = decision
                recipe = decision['recipe']
                write(dest/'recipe.json', recipe)
                inspect = inspect and recipe['steps']['finish'] != 'off'
            if replay or review:
                prior, expected = prior_record(old, saved, number)
                require(prior['recipe'] == recipe and prior['evidence'] == sample['sha256'],
                        'Frozen inputs changed')
                if adaptive:
                    require(prior['decision'] == decision, 'Adaptive analysis changed')
                inspect = prior['inspect_neck']
                approval = prior['approval'] if replay else approve(prior, expected, neck, spots)
            ticket = dest/'ticket.json'
            write(ticket, dict(recipe=recipe, evidence=sample['sha256'],
                               inspect_neck=inspect, approval=approval, **extra))
            key = digest(ticket)
            check_evidence(source, ticket, key)
            require(digest(script) == worker, 'Worker changed')
            if progress:
                progress('正在试修并检查各步改动')
            folder = execute(job, f'portrait{i}', script, source, [str(ticket), key])
            report = verify(folder, ticket, key, worker)
            if replay:
                require(report == expected, 'Replay differs')
            record = dict(sample=sample, input_row=number, state=report['state'], folder=folder.name,
                          ticket=key, report=digest(folder/'result/report.json'), proofs=proof_hashes(folder),
                          changed=report.get('changed', 0), pixel_hash=report.get('pixel_hash'),
                          spot_count=len(report.get('spot_previews', [])), **extra)
        except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError, SystemExit) as exc:
            record['error'] = f'{type(exc).__name__}: {exc}'
        index['rows'].append(record)
        print(i, record['state'], record.get('error', ''), flush=True)
    index['counts'] = dict(Counter(r['state'] for r in index['rows']))
    index['ok'] = 'failed' not in index['counts']
    write(work/'evaluation.json', index)
    publish(work, index)
    print(work/'index.html', flush=True)
    print(work/'evaluation.json', flush=True)
    if not index['ok']:
        raise ValueError('Some records failed. Only verified candidates are listed.')
    return job
