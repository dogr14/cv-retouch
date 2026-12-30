"""Three photographic finishes from an audited M6.6.5 trial or a new photograph."""
import argparse
import importlib.util
from pathlib import Path

import changzhao as cz
from changzhao.portrait import finish_m666
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


upstream = module('audit_m665')
color = upstream.batch
read, write, require = color.read, color.write, color.require


def assemble():
    code = (Path(finish_m666.__file__).read_text('utf8') + '\n\n'
            + Path(__file__).with_name('worker_m666.py').read_text('utf8'))
    compile(code, 'finish.py', 'exec')
    return code


def check_round(work, trial, rec, expected, field):
    name, item, doc, _ = expected
    folder = work/rec['folder']
    ticket = work/('ticket-'+name+'.json')
    require(rec['round'] == name and folder.resolve().parent == work
            and read(ticket) == doc and digest(ticket) == rec['ticket'], 'Changed trial ticket')
    task = read(folder/'round.json')
    require(task['source'] == item['source'] and task['input_sha256'] == doc['input_sha256']
            == digest(Path(task['source'])) and task['args'] == [str(ticket), rec['ticket']]
            and task['script_sha256'] == trial['worker'] == digest(folder/'task.py'), 'Changed task')
    result = folder/'result'
    report = read(result/'report.json')
    require(report['round'] == name and report['subject'] == doc['subject']
            and report['version'] == trial['version'] and digest(result/'report.json') == rec['report']
            and report['plan_hash'] == digest(result/field)
            and report['baseline_hash'] == doc['baseline_hash'], 'Unverified report or plan')
    require(all(digest(Path(v['path'])) == v['sha256'] for v in doc['files'].values()),
            'Changed evidence')
    return result, report


def inputs(previous, light_only=False):
    work = previous/'work'
    trial, audit = read(work/'trials.json'), read(work/'evaluation.json')
    source = cz.project.open(Path(trial['previous']))
    require(trial['version'] == 'M6.6.5' and audit['ok'] is True
            and digest(work/'color.py') == trial['worker']
            and digest(source/'work/evaluation.json') == trial['evaluation'], 'Expected M6.6.5')
    rows, skipped = color.inputs(source)
    require(trial['skipped'] == skipped == audit['summary']['skipped']
            and len(rows) == audit['summary']['scanned'], 'Changed cohort')
    records = []
    for rec, checked, row in zip(trial['records'], audit['rows'], rows, strict=True):
        name, item, doc, native = row
        result, report = check_round(work, trial, rec, row, 'color.npz')
        base = report['levels']['balanced']
        saved = checked['levels']['balanced']
        require(checked['round'] == name and checked['subject'] == doc['subject']
                and checked['folder'] == rec['folder'] and saved['protected_changes'] == 0
                and saved['changed'] == base['changed'], 'Wrong color baseline')
        if saved['changed']:
            native = result/'portrait_balanced.png'
        doc['files']['baseline'] = dict(path=str(native), sha256=digest(native))
        doc.update(baseline_hash=base['pixel_hash'], light_only=light_only)
        records.append((name, item, doc, native))
    return records, skipped


def run(previous, light_only=False):
    records, skipped = inputs(previous, light_only)
    job = cz.project.create('M666-finish')
    print('Trial', job, flush=True)
    work = job/'work'
    script = work/'finish.py'
    script.write_text(assemble(), encoding='utf8')
    worker = digest(script)
    saved, replay, score = [], None, (-1, -1)
    for name, item, doc, _ in records:
        ticket = work/('ticket-'+name+'.json')
        write(ticket, doc)
        require(digest(script) == worker, 'Changed finish worker')
        args = [str(ticket), digest(ticket)]
        folder = execute(job, 'finish'+str(int(name[:3])), script, item['source'], args)
        path = folder/'result/report.json'
        saved.append(dict(round=name, folder=folder.name, ticket=args[1], report=digest(path)))
        report = read(path)
        changed = report['levels']['editorial']['changed']
        reason = report['neck']['reason']
        print(name, changed, reason, flush=True)
        rank = (int(changed > 0 and reason == 'matched'), changed)
        if rank > score:
            score, replay = rank, folder
    if replay:
        task = read(replay/'round.json')
        other = execute(job, 'repeat', replay/'task.py', task['source'], task['args'], task)
        compare = color.sculpt.prior.prior.replay_outputs
        require(compare(replay) == compare(other), 'Finish replay differs')
    write(work/'trials.json', dict(version='M6.6.6', previous=str(previous), worker=worker,
                                   evaluation=digest(previous/'work/evaluation.json'),
                                   light_only=light_only, records=saved, skipped=skipped,
                                   replay=replay.name if replay else None))
    return job


def single(photo, subject):
    sculpt = color.sculpt
    relief = sculpt.prior
    job = relief.run(relief.single(photo, subject), 'both')
    relief.module('audit_m663').audit(job)
    job = sculpt.run(job)
    color.upstream.audit(job)
    job = color.run(job)
    upstream.audit(job)
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--previous', type=Path)
    group.add_argument('--input', type=Path)
    parser.add_argument('--subject', type=int)
    parser.add_argument('--light-only', action='store_true', help='Skip neck sampling and color matching')
    args = parser.parse_args()
    if args.previous and args.subject is not None:
        parser.error('--subject requires --input')
    prev = cz.project.open(args.previous) if args.previous else single(args.input, args.subject)
    job = run(prev, args.light_only)
    module('audit_m666').audit(job)
    print(job/'work/evaluation.json')


if __name__ == '__main__':
    main()
