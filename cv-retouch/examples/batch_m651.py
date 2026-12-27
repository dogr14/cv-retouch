"""Build M6.5.1 from verified M6.5 evidence, or run both on a new image."""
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


def assemble():
    def source(name):
        return Path(__file__).with_name(name+'.py').read_text('utf8')
    # Keep the M6.5 worker, including all output validation and round formats.
    worker = source('worker_m65')
    if worker.count("version='M6.5'") != 1:
        raise ValueError('Unexpected worker version')
    code = '\n\n'.join([
        source('spots_m651'), source('dodge_m65'), source('skin_m65'), source('tone_m651'),
        """plan_base = skin_plan

def skin_plan(rgb, weight, d, points):
    fields, meta = plan_base(rgb, weight, d, points)
    adapt_tone(rgb, weight, d, points, fields, meta)
    peak = fields['peak']
    if (peak.dtype != np.float32 or peak.shape != weight.shape or
            not np.isfinite(peak).all() or peak[weight<=0].any() or np.abs(peak).max()>14):
        raise ValueError('Invalid adjusted plan')
    return fields, meta
""",
        worker.replace("version='M6.5'", "version='M6.5.1'")])
    compile(code, 'skin.py', 'exec')
    return code


def read(path):
    return json.loads(path.read_text('utf8'))


def check_previous(work):
    ev = read(work/'evaluation.json')
    cohort = read(work/'cohort.json')
    rows = ev['rows']
    if (ev.get('ok') is not True or not rows or len(rows)!=len(cohort['samples'])
            or ev['summary']['worker']!=cohort['script_sha256'] or
            digest(work/'skin.py')!=cohort['script_sha256']):
        raise ValueError('An audited M6.5 project is required')
    for i,(row,sample) in enumerate(zip(rows,cohort['samples']),1):
        name = f'{i:03d}-skin{i}'
        if (row['round']!=name or row['report']['version']!='M6.5'
                or row['report']!=read(work/name/'result/report.json')
                or row['state']!=row['report']['state']
                or row['group']!=sample['group'] or row['report']['chosen']!=sample['subject']
                or row['input_sha256']!=sample['input_sha256']
                or row['source']!=Path(sample['source']).name
                or row['state']!=sample['state'] and row['state']!='skip_no_change'):
            raise ValueError('Invalid M6.5 row '+name)
    return cohort['samples']


def freeze(work, sample, number, dest):
    old = work/'protection'/number/'evidence.json'
    if (old.resolve()!=Path(sample['evidence']).resolve() or digest(old)!=sample['sha256']
            or digest(Path(sample['source']))!=sample['input_sha256']):
        raise ValueError('Changed input or protection data')
    info = read(old)
    files = {'report.json','subjects.png'}
    if sample['state']=='candidate':
        files.update(('allowed.png','guards.npz'))
    if (set(info['files'])!=files or any(info[key]!=sample[key]
            for key in ('input_sha256','subject','state','group'))):
        raise ValueError('Unexpected evidence')
    dest.mkdir()
    for name,sha in {**info['files'],'evidence.json':sample['sha256']}.items():
        shutil.copyfile(old.parent/name, dest/name)
        if digest(dest/name)!=sha:
            raise ValueError('Changed '+name)
    return dict(sample, evidence=str(dest/'evidence.json'))


def run(previous):
    old = previous/'work'
    key = digest(old/'evaluation.json')
    samples = check_previous(old)
    code = assemble()
    job = cz.project.create('M651-skin')
    print('Job',job,flush=True)
    work = job/'work'
    script = work/'skin.py'
    script.write_text(code,encoding='utf8')
    frozen = digest(script)
    (work/'protection').mkdir()
    records = [freeze(old,s,f'{i:03d}',work/'protection'/f'{i:03d}') for i,s in enumerate(samples,1)]
    cohort = dict(script_sha256=frozen,previous=str(previous),previous_sha256=key,samples=records)
    (work/'cohort.json').write_text(json.dumps(cohort,ensure_ascii=False,indent=2),'utf8')
    replay = None
    for i,sample in enumerate(records,1):
        if digest(script)!=frozen or digest(Path(sample['source']))!=sample['input_sha256']:
            raise ValueError('Changed source or worker')
        folder = execute(job,'skin'+str(i),script,sample['source'],[sample['evidence'],sample['sha256']])
        if replay is None and read(folder/'result/report.json')['state']=='candidate':
            replay = folder
    replay = replay or folder
    record = read(replay/'round.json')
    execute(job,'repeat',replay/'task.py',record['source'],record['args'],record)
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--previous',type=Path)
    inputs.add_argument('--input',type=Path)
    parser.add_argument('--subject',type=int)
    args = parser.parse_args()
    audit = module('audit_m65')
    if args.previous:
        if args.subject is not None:
            parser.error('--subject requires --input')
        previous = cz.project.open(args.previous)
    else:
        baseline = module('batch_m65')
        items = baseline.prepare_single(args.input.resolve(strict=True),args.subject)
        previous = baseline.run(items, name='M651-baseline')
        audit.audit(previous)
    job = run(previous)
    audit.audit(job)
    module('compare_m651').compare(job)
    print(module('review_m651').generate(job))


if __name__=='__main__':
    main()
