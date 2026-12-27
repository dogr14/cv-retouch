"""Independent M6.4.3 decoded-output and lock checks, including explicit trials."""
import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


def sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


common = sibling('audit_m64')
require = common.require
LOCKS = {'brows','eyes','irises','nose','lips','boundary','other_faces','non_skin',
         'strands','lines','pigment','glints'}


def read(path):
    return json.loads(path.read_text('utf8'))


def inspect_locks(result, report, record):
    require(report['mesh']['reason']=='verified' and
            {report['mesh']['provider'], report['pose']['provider'],
             *report['parsers']} == {'DmlExecutionProvider'}, 'GPU evidence missing')
    x,y,r,b = report['roi_xyxy']
    turn = report['quarter_turn']
    with Image.open(result/'allowed.png') as mask:
        allowed = np.rot90(np.asarray(mask.crop((x,y,r,b)))>0, turn)
        require(mask.getbbox() is not None and
                all(v>=0 for v in (x,y,mask.width-r,mask.height-b)), 'Bad crop')
        pw,ph = report['preview_wh']
        for s in report['subjects']:
            if s['id'] != report['chosen']:
                u,v,w,h = s['lock_box']
                rect = (u*mask.width//pw, v*mask.height//ph,
                        -(-(u+w)*mask.width//pw), -(-(v+h)*mask.height//ph))
                require(mask.crop(rect).getbbox() is None, 'Non-target face editable')
    with np.load(result/'guards.npz', allow_pickle=False) as pack:
        require(LOCKS == set(report['masks']), 'Incomplete protection')
        points = pack['xy478']
        require(points.shape == (478,2) and np.isfinite(points).all(), 'Bad landmark array')
        weights = pack['weights']
        require(weights.shape == allowed.shape and np.isfinite(weights).all()
                and weights.min() >= 0 and weights.max() <= 1 and
                not weights[~allowed].any(), 'Weight outside support')
        for key in LOCKS:
            lock = pack[key]
            require(lock.shape == allowed.shape and lock.dtype == bool and
                    int(lock.sum()) == report['masks'][key] and not (allowed & lock).any(),
                    f'Lock violation: {key}')
    # Compare the actual decoded upright crop, independently of the worker preview.
    before = np.rot90(cz.load(record['source'])[y:b,x:r,:3],turn).copy()
    with Image.open(result/'portrait.png') as image:
        after = np.rot90(np.asarray(image.crop((x,y,r,b)))[...,:3], turn)
    delta = np.abs(after.astype(np.int16)-before).max(axis=2)
    changed = delta > 0
    require(int(changed.sum()) == report['changed'] and not changed[~allowed].any(),
            'Inconsistent native delta')
    with Image.open(result/'inspection.png') as view:
        require(view.size == (4*before.shape[1],before.shape[0]), 'Review size mismatch')
        for i, pixels in [(0,before),(2,after)]:
            tile = view.crop((i*before.shape[1],0,(i+1)*before.shape[1],before.shape[0]))
            require(np.array_equal(np.asarray(tile),pixels), 'Wrong inspection crop')
    return dict(protected_changes=0, mean_changed_delta=round(float(delta[changed].mean()),3),
                p95_delta=int(np.percentile(delta[changed],95)), allowed_pixels=int(allowed.sum()))


def verify(job, expected_worker):
    work = job/'work'
    require(digest(work/'trial.py') == expected_worker,'Worker differs from frozen trial')
    seen, rows = {}, []
    for manifest in sorted(work.glob('*/round.json')):
        folder = manifest.parent
        record = read(manifest)
        report = read(folder/'result/report.json')
        require(record['script_sha256'] == expected_worker and
                report['yunet']['provider']=='DmlExecutionProvider', 'Inconsistent worker/provider')
        row = dict(round=folder.name, input_sha256=record['input_sha256'], report=report)
        common.audit(folder, row, seen)
        request = int(record['args'][0]) if record['args'] else None
        require(report['selection']['requested']==request,'Wrong selection')
        if request is not None:
            require(report['chosen']==request, 'Selected a different person')
        if row['state']=='candidate':
            row['metrics'] = inspect_locks(folder/'result',report,record)
        if 'repeat_of' in row:
            previous = next(r for r in rows if r['round']==row['repeat_of'])
            require(previous['report']==report, 'Different replay diagnostics')
        rows.append(row)
        print(job.name,folder.name,row['state'],flush=True)
    require(rows and any('repeat_of' in r for r in rows),'Missing replay')
    return rows


def evaluate(job, previous, selections):
    work = job/'work'
    sha = digest(work/'trial.py')
    base = read(previous/'work/evaluation.json')
    old = {r['input_sha256']:r for r in base['rows']}
    require(base['ok'] and len(old)==44,'Previous cohort not verified')
    rounds = verify(job,sha)
    require(any('repeat_of' in r and r['state']=='candidate' for r in rounds),
            'No candidate replay')
    rows = [r for r in rounds if 'repeat_of' not in r]
    require(len(rows)==44 and {r['input_sha256'] for r in rows}==old.keys(),'Inputs changed')
    for row in rows:
        prior = old[row['input_sha256']]
        require(row['report']['selection']['requested'] is None, 'Explicit round in automatic set')
        was, now = prior['state']=='candidate', row['state']=='candidate'
        change = ('retained' if was else 'gain') if now else ('loss' if was else 'excluded')
        row.update(group=prior['group'],previous=prior['state'],change=change)
    auto = {r['input_sha256']:r for r in rows}
    summary = {g:dict(Counter(r['state'] for r in rows if r['group']==g))
               for g in ('baseline','holdout')}
    summary['changes'] = dict(Counter(r['change'] for r in rows))
    summary['worker'] = sha
    for extra in selections:
        require(extra != job and extra.parent==job.parent, 'Unexpected selection job')
        chosen = verify(extra,sha)
        require(len(chosen)==2 and chosen[1].get('repeat_of')==chosen[0]['round'],'Expected one selection and replay')
        row = chosen[0]
        original = auto[row['input_sha256']]
        require(row['report']['subjects']==original['report']['subjects'] and
                row['report']['selection']['reason']=='explicit', 'Face numbering changed')
        row.update(group='selected',change='manual',previous=original['state'],job=extra.name)
        rows.append(row)
    summary['selected'] = dict(Counter(r['state'] for r in rows if r['group']=='selected'))
    summary['replays'] = len(rounds)-44+len(selections)
    data = dict(ok=True,summary=summary,rows=rows)
    (work/'evaluation.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),'utf8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    parser.add_argument('previous',type=Path)
    parser.add_argument('selections',nargs='*',type=Path)
    args = parser.parse_args()
    evaluate(cz.project.open(args.job),cz.project.open(args.previous),
             [cz.project.open(s) for s in args.selections])
