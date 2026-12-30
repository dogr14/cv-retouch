"""Local red and yellow correction after an audited M6.6.4 balanced render."""
import argparse
import importlib.util
from pathlib import Path

import changzhao as cz
from changzhao.portrait import chroma_m665
from changzhao.run import digest, execute


spec = importlib.util.spec_from_file_location('audit_m664', Path(__file__).with_name('audit_m664.py'))
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)
sculpt = upstream.batch
read, write, require = upstream.read, upstream.write, upstream.require


def assemble():
    def source(name):
        return Path(__file__).with_name(name+'.py').read_text('utf8')
    loader, marker, _ = source('worker_m663').partition('\ndef run(source, path, key):')
    require(marker and 'def load_inputs(' in loader, 'Unknown M6.6.3 loader')
    code = '\n\n'.join((loader, Path(chroma_m665.__file__).read_text('utf8'), source('worker_m665')))
    compile(code, 'color.py', 'exec')
    return code


def inputs(previous):
    work = previous/'work'
    trial, audit = read(work/'trials.json'), read(work/'evaluation.json')
    require(trial['version'] == 'M6.6.4' and audit['ok'] is True
            and digest(work/'sculpt.py') == trial['worker'], 'Expected audited M6.6.4')
    expected, skipped = sculpt.inputs(cz.project.open(Path(trial['previous'])))
    require(skipped == trial['skipped'] == audit['summary']['skipped']
            and len(expected) == audit['summary']['scanned'], 'Changed cohort')
    records = []
    for rec, checked, row in zip(trial['records'], audit['rows'], expected, strict=True):
        name, item, doc, native = row
        result, report, _ = upstream.check_inputs(work, rec, row, trial['worker'])
        base = report['levels']['balanced']
        saved = checked['levels']['balanced']
        require(checked['round'] == name and checked['subject'] == doc['subject']
                and checked['folder'] == rec['folder'] and saved['protected_changes'] == 0
                and saved['changed'] == base['dodge']+base['burn']
                and saved['dodge'] == base['dodge'] and saved['burn'] == base['burn'],
                'Mismatched M6.6.4 evidence')
        if saved['changed']:
            native = result/'portrait_balanced.png'
        plan = result/'sculpt.npz'
        doc['files']['sculpt'] = dict(path=str(plan), sha256=digest(plan))
        doc['relief_hash'] = doc['baseline_hash']
        doc['baseline_hash'] = base['pixel_hash']
        records.append((name, item, doc, native))
    return records, skipped


def run(previous):
    records, skipped = inputs(previous)
    job = cz.project.create('M665-color')
    print('Trial', job, flush=True)
    work = job/'work'
    script = work/'color.py'
    script.write_text(assemble(), encoding='utf8')
    frozen = digest(script)
    saved, replay, most = [], None, -1
    for name, item, doc, _ in records:
        ticket = work/('ticket-'+name+'.json')
        write(ticket, doc)
        require(digest(script) == frozen, 'Changed trial worker')
        args = [str(ticket), digest(ticket)]
        folder = execute(job, 'color'+str(int(name[:3])), script, item['source'], args)
        report = folder/'result/report.json'
        saved.append(dict(round=name, folder=folder.name, ticket=args[1], report=digest(report)))
        levels = read(report)['levels']
        print(name, *(levels[k]['changed'] for k in ('light', 'balanced', 'strong')), flush=True)
        if levels['strong']['changed'] > most:
            replay, most = folder, levels['strong']['changed']
    if replay:
        rec = read(replay/'round.json')
        other = execute(job, 'repeat', replay/'task.py', rec['source'], rec['args'], rec)
        outputs = sculpt.prior.prior.replay_outputs
        require(outputs(replay) == outputs(other), 'Color replay differs')
    write(work/'trials.json', dict(version='M6.6.5', previous=str(previous), worker=frozen,
                                   evaluation=digest(previous/'work/evaluation.json'),
                                   records=saved, skipped=skipped, replay=replay.name if replay else None))
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--previous', type=Path)
    group.add_argument('--input', type=Path)
    parser.add_argument('--subject', type=int)
    args = parser.parse_args()
    if args.previous:
        if args.subject is not None:
            parser.error('--subject requires --input')
        previous = cz.project.open(args.previous)
    else:
        relief = sculpt.prior
        trial = relief.run(relief.single(args.input, args.subject), 'both')
        relief.module('audit_m663').audit(trial)
        previous = sculpt.run(trial)
        upstream.audit(previous)
    job = run(previous)
    sculpt.prior.module('audit_m665').audit(job)
    print(job/'work/evaluation.json')


if __name__ == '__main__':
    main()
