"""Create an M6.5 skin trial from an audited M6.4.3 group or a new portrait."""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import changzhao as cz
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def read(path):
    return json.loads(path.read_text('utf8'))


def write(path, data):
    with path.open('x',encoding='utf8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)


def assemble():
    code = '\n\n'.join(Path(__file__).with_name(name+'_m65.py').read_text('utf8')
                       for name in ('spots','dodge','skin','worker'))
    compile(code,'skin.py','exec')
    return code


def previous_rows(previous):
    data = read(previous/'work/evaluation.json')
    rows = data['rows']
    auto = [r['input_sha256'] for r in rows if r['group']!='selected']
    extra = [r for r in rows if r['group']=='selected']
    if (not data['ok'] or len(auto)!=44 or len(set(auto))!=44 or len(extra)!=4
            or not all(r['input_sha256'] in auto for r in extra)):
        raise ValueError('Expected the verified M6.4.3 cohort')
    for row in rows:
        root = cz.project.open(previous.parent/row.get('job',previous.name))
        folder = (root/'work'/row['round']).resolve(strict=True)
        if folder.parent != root/'work':
            raise ValueError('Unexpected previous round')
        yield folder,row


def prepare_single(source, subject):
    if subject is not None and subject < 1:
        raise ValueError('Subject numbering starts at 1')
    job = cz.project.create('M65-protection')
    script = job/'work/trial.py'
    script.write_text(module('batch_m643').assemble(),'utf8')
    folder = execute(job,'protect',script,source,[] if subject is None else [str(subject)])
    ref = read(folder/'result/report.json')
    item = dict(group='single',state=ref['state'],report=ref,source=source.name,
                input_sha256=digest(source),round=folder.name)
    return [(folder,item)]


def freeze(folder, row, dest):
    manifest = read(folder/'round.json')
    src = Path(manifest['source'])
    report = read(folder/'result/report.json')
    key = row['input_sha256']
    if (digest(src)!=key or manifest['input_sha256']!=key or manifest['script_sha256']!=digest(folder/'task.py')
            or row['report']!=report or row['state']!=report['state'] or row['source']!=src.name):
        raise ValueError('Inconsistent protection record: '+str(folder))
    names = ['subjects.png','report.json']
    if row['state']=='candidate':
        names.extend(['guards.npz','allowed.png'])
    dest.mkdir()
    for name in names:
        shutil.copyfile(folder/'result'/name,dest/name)
    entry = dict(input_sha256=key, subject=report['chosen'], group=row['group'],
                 state=row['state'], origin=str(folder), files={k:digest(dest/k) for k in names})
    ticket = dest/'evidence.json'
    write(ticket,entry)
    return dict(source=str(src),input_sha256=key,group=row['group'],subject=report['chosen'],
                state=entry['state'],evidence=str(ticket),sha256=digest(ticket))


def run(records, name='M65-skin'):
    code = assemble()
    job = cz.project.create(name)
    print('Job',job,flush=True)
    script = job/'work/skin.py'
    script.write_text(code,'utf8')
    frozen = digest(script)
    evidence = job/'work/protection'
    evidence.mkdir()
    samples = [freeze(folder,row,evidence/f'{index:03d}')
               for index,(folder,row) in enumerate(records,1)]
    write(job/'work/cohort.json',dict(script_sha256=frozen, samples=samples))
    replay = None
    for i,row in enumerate(samples,1):
        if digest(script)!=frozen or digest(Path(row['source']))!=row['input_sha256']:
            raise ValueError('Worker or input changed')
        trial = execute(job,'skin'+str(i),script,row['source'],[row['evidence'],row['sha256']])
        new = read(trial/'result/report.json')
        if replay is None and new['state']=='candidate':
            replay = trial
    replay = replay or trial
    record = read(replay/'round.json')
    execute(job,'repeat',replay/'task.py',record['source'],record['args'],record)
    return job


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--previous',type=Path)
    inputs.add_argument('--input',type=Path)
    parser.add_argument('--subject',type=int)
    args = parser.parse_args()
    if args.previous:
        if args.subject is not None:
            parser.error('--subject requires --input')
        records = previous_rows(cz.project.open(args.previous))
    else:
        records = prepare_single(args.input.resolve(strict=True),args.subject)
    job = run(records)
    module('audit_m65').audit(job)
    module('compare_m65').compare(job)
    module('review_m65').generate(job)
    print(job/'work/review.html')
