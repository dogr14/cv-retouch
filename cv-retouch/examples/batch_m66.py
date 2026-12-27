"""Opt-in M6.6 trial. Reuse an audited M6.5.1 cohort or protect a new photo."""
import argparse
import importlib.util
from pathlib import Path

import changzhao as cz
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


baseline = module('batch_m651')
skin = module('batch_m65')
audit = module('audit_m65')


def assemble():
    code = baseline.assemble()
    marker = '    adapt_tone(rgb, weight, d, points, fields, meta)'
    version = "version='M6.5.1'"
    if code.count(marker) != 1 or code.count(version) != 1:
        raise ValueError('Unexpected M6.5.1 worker')
    structure = Path(__file__).with_name('structure_m66.py').read_text('utf8')
    code = structure + '\n' + code.replace(version, "version='M6.6'").replace(
        marker, marker + '\n    protect_structure(rgb, weight, d, fields, meta)')
    compile(code, 'skin.py', 'exec')
    return code


def checked_samples(old):
    ev = skin.read(old/'evaluation.json')
    cohort = skin.read(old/'cohort.json')
    samples = cohort['samples']
    if (ev.get('ok') is not True or not samples or len(samples) != len(ev['rows'])
            or digest(old/'skin.py') != cohort['script_sha256']
            or ev['summary']['worker'] != cohort['script_sha256']):
        raise ValueError('An audited M6.5.1 project is required')
    for i, (row, sample) in enumerate(zip(ev['rows'], samples), 1):
        name = f'{i:03d}-skin{i}'
        report = row['report']
        if (row['round'] != name or report['version'] != 'M6.5.1'
                or report != skin.read(old/name/'result/report.json')
                or row['state'] != report['state'] or report['previous'] != sample['state']
                or row['source'] != Path(sample['source']).name
                or report['chosen'] != sample['subject'] or row['group'] != sample['group']
                or row['input_sha256'] != sample['input_sha256']):
            raise ValueError('Mismatched M6.5.1 trial '+name)
    return samples


def run(previous):
    old = previous/'work'
    key = digest(old/'evaluation.json')
    samples = checked_samples(old)
    code = assemble()
    job = cz.project.create('M66-skin')
    print('Job', job, flush=True)
    work = job/'work'
    script = work/'skin.py'
    script.write_text(code, encoding='utf8')
    frozen = digest(script)
    (work/'protection').mkdir()
    records = [baseline.freeze(old, s, f'{i:03d}', work/'protection'/f'{i:03d}')
               for i, s in enumerate(samples, 1)]
    skin.write(work/'cohort.json', dict(script_sha256=frozen, previous=str(previous),
                                      previous_sha256=key, samples=records))
    replay = None
    for i, sample in enumerate(records, 1):
        if digest(script) != frozen or digest(Path(sample['source'])) != sample['input_sha256']:
            raise ValueError('Changed source or worker')
        folder = execute(job, 'skin'+str(i), script, sample['source'],
                         [sample['evidence'], sample['sha256']])
        if replay is None and skin.read(folder/'result/report.json')['state'] == 'candidate':
            replay = folder
    replay = replay or folder
    record = skin.read(replay/'round.json')
    execute(job, 'repeat', replay/'task.py', record['source'], record['args'], record)
    audit.audit(job)
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--previous', type=Path)
    inputs.add_argument('--input', type=Path)
    parser.add_argument('--subject', type=int)
    args = parser.parse_args()
    if args.previous:
        if args.subject is not None:
            parser.error('--subject requires --input')
        previous = cz.project.open(args.previous)
    else:
        items = skin.prepare_single(args.input.resolve(strict=True), args.subject)
        first = skin.run(items, name='M66-baseline')
        audit.audit(first)
        previous = baseline.run(first)
        audit.audit(previous)
    job = run(previous)
    module('compare_m66').compare(job)
    print(job/'work/comparison.json')


if __name__ == '__main__':
    main()
