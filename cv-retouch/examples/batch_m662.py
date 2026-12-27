"""Build M6.6.2 spot previews, or apply an explicit selection from that review."""
import argparse
import hashlib
import importlib.util
from pathlib import Path

from PIL import Image
import changzhao as cz
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


helpers = module('spot_review_m651')
read, write, require = helpers.read, helpers.write, helpers.require


def assemble():
    code = '\n\n'.join(Path(__file__).with_name(k+'_m662.py').read_text('utf8')
                       for k in ('spots', 'worker'))
    compile(code, 'spots.py', 'exec')
    return code


def replay_outputs(folder):
    outputs = {}
    for path in (folder/'result').iterdir():
        if path.suffix == '.png':
            with Image.open(path) as im:
                # The runtime creates sRGB profiles at save time. Bytes
                # 24..35 encode the creation date, independent of color.
                icc = im.info['icc_profile']
                outputs[path.name] = (im.mode, im.size, hashlib.sha256(im.tobytes()).digest(),
                                      icc[:24], icc[36:])
        elif path.is_file():
            outputs[path.name] = digest(path)
    return outputs


def source_rows(source):
    work = source/'work'
    ev, cohort = read(work/'evaluation.json'), read(work/'cohort.json')
    frozen = cohort['script_sha256']
    require(ev['ok'] and ev['summary']['worker'] == frozen == digest(work/'skin.py')
            and read(work/'comparison.json')['evaluation_sha256'] == digest(work/'evaluation.json'),
            'Expected an audited M6.6.1 project with its comparison')
    pairs = list(zip(ev['rows'], cohort['samples'], strict=True))
    for i, (row, item) in enumerate(pairs, 1):
        require(row['round'] == f'{i:03d}-skin{i}' and row['report']['version'] == 'M6.6.1'
                and row['state'] == row['report']['state'] and item['subject'] == row['report']['chosen']
                and row['input_sha256'] == item['input_sha256'], 'Wrong source record')
    return frozen, pairs


def ticket_for(source, row, item, frozen):
    folder = source/'work'/row['round']
    require(helpers.audit.audit_row(folder, item, frozen) == row, 'Changed M6.6.1 result')
    files = {k: folder/'result'/(k+'.png') for k in ('original', 'balanced')}
    files.update(report=folder/'result/report.json', guards=Path(item['evidence']).with_name('guards.npz'))
    return dict(round=row['round'], subject=item['subject'], input_sha256=row['input_sha256'],
                files={k: dict(path=str(p), sha256=digest(p)) for k, p in files.items()})


def scan(source):
    key = digest(source/'work/evaluation.json')
    frozen, pairs = source_rows(source)
    job = cz.project.create('M662-review')
    print('Review', job, flush=True)
    work = job/'work'
    script = work/'spots.py'
    script.write_text(assemble(), encoding='utf8')
    worker = digest(script)
    records, replay = [], None
    for i, (row, item) in enumerate(pairs, 1):
        if row['state'] != 'candidate':
            continue
        ticket = work/('ticket-'+row['round']+'.json')
        write(ticket, ticket_for(source, row, item, frozen))
        require(digest(script) == worker, 'Worker changed')
        folder = execute(job, 'spots'+str(i), script, item['source'], [str(ticket), digest(ticket)])
        records.append(dict(round=row['round'], folder=folder.name, ticket=digest(ticket),
                            report=digest(folder/'result/spots.json')))
        if replay is None and read(folder/'result/spots.json')['results']:
            replay = folder
    repeat = None
    if replay:
        rec = read(replay/'round.json')
        other = execute(job, 'repeat', replay/'task.py', rec['source'], rec['args'], rec)
        require(replay_outputs(replay) == replay_outputs(other), 'Different replay')
        repeat = replay.name
    require(key == digest(source/'work/evaluation.json'), 'Audit changed')
    write(work/'scan.json', dict(version='M6.6.2', source=str(source), evaluation=key,
                                 worker=worker, records=records, replay=repeat,
                                 skipped=len(pairs)-len(records)))
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--round')
    parser.add_argument('--ids', type=int, nargs='+')
    parser.add_argument('--level', choices=['light', 'balanced', 'strong'])
    args = parser.parse_args()
    project = cz.project.open(args.project)
    verify = module('audit_m662')
    if any(a is not None for a in (args.round, args.ids, args.level)):
        if not (args.round and args.ids and args.level):
            parser.error('Selection requires --round, --ids and --level together')
        print(verify.apply(project, args.round, args.ids, args.level))
    else:
        job = scan(project)
        verify.audit(job)
        print(job/'work/preview-audit.json')


if __name__ == '__main__':
    main()
