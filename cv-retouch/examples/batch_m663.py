"""Local under-eye and fold trials, starting from a frozen M6.6.1 balanced plan."""
import argparse
import importlib.util
from pathlib import Path

import changzhao as cz
from changzhao.portrait import relief_m663
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


prior = module('batch_m662')
read, write, require = prior.read, prior.write, prior.require


def assemble():
    code = (Path(relief_m663.__file__).read_text('utf8') + '\n\n'
            + Path(__file__).with_name('worker_m663.py').read_text('utf8'))
    compile(code, 'relief.py', 'exec')
    return code


def run(source, region='both'):
    work = source/'work'
    key = digest(work/'evaluation.json')
    frozen, pairs = prior.source_rows(source)
    code = assemble()
    job = cz.project.create('M663-relief')
    print('Trial', job, flush=True)
    out = job/'work'
    script = out/'relief.py'
    script.write_text(code, 'utf8')
    worker = digest(script)
    records, replay = [], None
    for i, (row, item) in enumerate(pairs, 1):
        if row['state'] != 'candidate':
            continue
        name = row['round']
        doc = prior.ticket_for(source, row, item, frozen)
        plan = work/name/'result/corrections.npz'
        doc['files']['plan'] = dict(path=str(plan), sha256=digest(plan))
        doc['region'] = region
        ticket = out/('ticket-'+name+'.json')
        write(ticket, doc)
        require(digest(script) == worker, 'Worker changed')
        args = [str(ticket), digest(ticket)]
        folder = execute(job, 'relief'+str(i), script, item['source'], args)
        records.append(dict(round=name, folder=folder.name, ticket=args[1]))
        if replay is None and read(folder/'result/report.json')['levels']['balanced']['changed']:
            replay = folder
    repeat = None
    if records:
        replay = replay or folder
        rec = read(replay/'round.json')
        other = execute(job, 'repeat', replay/'task.py', rec['source'], rec['args'], rec)
        require(prior.replay_outputs(replay) == prior.replay_outputs(other), 'Replay mismatch')
        repeat = replay.name
    require(key == digest(work/'evaluation.json'), 'Source audit changed')
    write(out/'trials.json', dict(version='M6.6.3', source=str(source), evaluation=key,
                                   worker=worker, region=region, records=records, replay=repeat,
                                   skipped=len(pairs)-len(records)))
    return job


def single(path, subject):
    m661 = module('batch_m661')
    m66 = m661.m66
    items = m66.skin.prepare_single(path.resolve(strict=True), subject)
    first = m66.skin.run(items, name='M663-baseline')
    m66.audit.audit(first)
    second = m66.baseline.run(first)
    m66.audit.audit(second)
    source = m661.run(m66.run(second))
    module('compare_m661').compare(source)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--previous', type=Path)
    inputs.add_argument('--input', type=Path)
    parser.add_argument('--subject', type=int)
    parser.add_argument('--region', choices=('eyes', 'folds', 'both'), default='both')
    args = parser.parse_args()
    if args.previous and args.subject is not None:
        parser.error('--subject requires --input')
    source = cz.project.open(args.previous) if args.previous else single(args.input, args.subject)
    job = run(source, args.region)
    module('audit_m663').audit(job)
    print(job/'work/evaluation.json')


if __name__ == '__main__':
    main()
