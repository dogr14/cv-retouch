"""Opt-in facial dodge and burn from an audited M6.6.3 trial or a new portrait."""
import argparse
import importlib.util
from pathlib import Path

import changzhao as cz
from changzhao.portrait import sculpt_m664
from changzhao.run import digest, execute


spec = importlib.util.spec_from_file_location('batch_m663', Path(__file__).with_name('batch_m663.py'))
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
read, write, require = prior.read, prior.write, prior.require


def assemble():
    def source(name):
        return Path(__file__).with_name(name+'.py').read_text('utf8')
    # Freeze the original M6.6.1 reconstruction with the trial for replay.
    loader, marker, _ = source('worker_m663').partition('\ndef run(source, path, key):')
    require(marker and 'def load_inputs(' in loader, 'Unexpected M6.6.3 loader')
    code = '\n\n'.join([loader, Path(sculpt_m664.__file__).read_text('utf8'), source('worker_m664')])
    compile(code, 'sculpt.py', 'exec')
    return code


def inputs(previous):
    work = previous/'work'
    trial, audit = read(work/'trials.json'), read(work/'evaluation.json')
    skin = cz.project.open(Path(trial['source']))
    require(trial['version'] == 'M6.6.3' and audit['ok'] is True
            and trial['worker'] == digest(work/'relief.py')
            and trial['evaluation'] == digest(skin/'work/evaluation.json')
            and trial['region'] == audit['summary']['region'], 'Expected audited M6.6.3 evidence')
    _, pairs = prior.prior.source_rows(skin)
    rows = [(row, item) for row, item in pairs if row['state'] == 'candidate']
    require(len(pairs)-len(rows) == trial['skipped'] == audit['summary']['skipped']
            and len(rows) == audit['summary']['scanned'], 'Changed cohort')
    records = []
    for (row, item), rec, checked in zip(rows, trial['records'], audit['rows'], strict=True):
        name = row['round']
        folder = rec['folder']
        require(rec['round'] == checked['round'] == name and folder == checked['folder']
                and (work/folder).resolve().parent == work, 'Mismatched trial')
        ticket = work/('ticket-'+name+'.json')
        task = read(work/folder/'round.json')
        doc = read(ticket)
        require(digest(ticket) == rec['ticket'] and task['args'] == [str(ticket), rec['ticket']]
                and task['script_sha256'] == trial['worker'] == digest(work/folder/'task.py')
                and task['source'] == item['source'] and doc['round'] == name
                and doc['input_sha256'] == item['input_sha256'] == task['input_sha256']
                and doc['subject'] == item['subject'] and doc['region'] == trial['region'],
                'Unmatched M6.6.3 source')
        result = work/folder/'result'
        report = read(result/'report.json')
        baseline = report['levels']['balanced']
        require(report['round'] == name and report['subject'] == item['subject']
                and report['region'] == trial['region']
                and baseline['changed'] == checked['levels']['balanced']['changed'],
                'Wrong relief report')
        native = (result/'portrait_balanced.png' if baseline['changed'] else
                  skin/'work'/name/'result/portrait_balanced.png')
        relief = result/'relief.npz'
        doc['files']['relief'] = dict(path=str(relief), sha256=digest(relief))
        doc['baseline_hash'] = baseline['pixel_hash']
        records.append((name, item, doc, native))
    return records, trial['skipped']


def run(previous):
    records, skipped = inputs(previous)
    code = assemble()
    job = cz.project.create('M664-sculpt')
    print('Trial', job, flush=True)
    work = job/'work'
    script = work/'sculpt.py'
    script.write_text(code, encoding='utf8')
    frozen = digest(script)
    replay, saved = None, []
    for name, item, doc, native in records:
        ticket = work/('ticket-'+name+'.json')
        write(ticket, doc)
        require(digest(script) == frozen, 'Changed sculpt worker')
        args = [str(ticket), digest(ticket)]
        folder = execute(job, 'sculpt'+str(int(name[:3])), script, item['source'], args)
        saved.append(dict(round=name, folder=folder.name, ticket=args[1]))
        stats = read(folder/'result/report.json')['levels']['balanced']
        if replay is None and stats['dodge'] and stats['burn']:
            replay = folder
    repeat = None
    if saved:
        replay = replay or folder
        rec = read(replay/'round.json')
        other = execute(job, 'repeat', replay/'task.py', rec['source'], rec['args'], rec)
        require(prior.prior.replay_outputs(replay) == prior.prior.replay_outputs(other),
                'Sculpt replay differs')
        repeat = replay.name
    write(work/'trials.json', dict(version='M6.6.4', previous=str(previous), worker=frozen,
                                   records=saved, skipped=skipped, replay=repeat))
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--previous', type=Path)
    source.add_argument('--input', type=Path)
    parser.add_argument('--subject', type=int)
    args = parser.parse_args()
    if args.previous:
        if args.subject is not None:
            parser.error('--subject requires --input')
        previous = cz.project.open(args.previous)
    else:
        previous = prior.run(prior.single(args.input, args.subject), 'both')
        prior.module('audit_m663').audit(previous)
    job = run(previous)
    prior.module('audit_m664').audit(job)
    print(job/'work/evaluation.json')


if __name__ == '__main__':
    main()
