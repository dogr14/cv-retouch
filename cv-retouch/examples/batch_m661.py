"""Adaptive small-face shadow recovery from a verified M6.6 trial or a new photo."""
import argparse
import importlib.util
from pathlib import Path

import changzhao as cz
from changzhao.run import digest, execute


spec = importlib.util.spec_from_file_location('batch_m66', Path(__file__).with_name('batch_m66.py'))
m66 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m66)
read = m66.skin.read


def assemble():
    code = m66.assemble()
    marker = '    protect_structure(rgb, weight, d, fields, meta)'
    version = "version='M6.6'"
    if code.count(marker) != 1 or code.count(version) != 1:
        raise ValueError('Unexpected M6.6 worker')
    recovery = Path(__file__).with_name('recovery_m661.py').read_text('utf8')
    code = recovery + '\n' + code.replace(version, "version='M6.6.1'").replace(
        marker, marker + '\n    recover_shadows(rgb, weight, d, fields, meta)')
    compile(code, 'skin.py', 'exec')
    return code


def checked_samples(old):
    cohort = read(old/'cohort.json')
    audit = read(old/'evaluation.json')
    samples = cohort['samples']
    if (not samples or audit['ok'] is not True or len(samples) != len(audit['rows'])
            or digest(old/'skin.py') != audit['summary']['worker']
            or cohort['script_sha256'] != audit['summary']['worker']):
        raise ValueError('An audited M6.6 project is required')
    for i, (row, sample) in enumerate(zip(audit['rows'], samples), 1):
        name = f'{i:03d}-skin{i}'
        ref = row['report']
        if (row['round'] != name or ref['version'] != 'M6.6'
                or ref != read(old/name/'result/report.json')
                or row['state'] != ref['state'] or ref['previous'] != sample['state']
                or row['source'] != Path(sample['source']).name
                or ref['chosen'] != sample['subject'] or row['group'] != sample['group']
                or row['input_sha256'] != sample['input_sha256']):
            raise ValueError('Unmatched M6.6 record '+name)
    return samples


def run(previous):
    old = previous/'work'
    key = digest(old/'evaluation.json')
    samples = checked_samples(old)
    code = assemble()
    job = cz.project.create('M661-skin')
    print('Job', job, flush=True)
    work = job/'work'
    script = work/'skin.py'
    script.write_text(code, encoding='utf8')
    frozen = digest(script)
    (work/'protection').mkdir()
    records = [m66.baseline.freeze(old, s, f'{i:03d}', work/'protection'/f'{i:03d}')
               for i, s in enumerate(samples, 1)]
    m66.skin.write(work/'cohort.json', dict(script_sha256=frozen, previous=str(previous),
                                          previous_sha256=key, samples=records))
    replay = None
    for i, sample in enumerate(records, 1):
        if digest(script) != frozen or digest(Path(sample['source'])) != sample['input_sha256']:
            raise ValueError('Worker or source changed')
        folder = execute(job, 'skin'+str(i), script, sample['source'],
                         [sample['evidence'], sample['sha256']])
        if replay is None and read(folder/'result/report.json')['state'] == 'candidate':
            replay = folder
    replay = replay or folder
    record = read(replay/'round.json')
    execute(job, 'repeat', replay/'task.py', record['source'], record['args'], record)
    m66.audit.audit(job)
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
        items = m66.skin.prepare_single(args.input.resolve(strict=True), args.subject)
        first = m66.skin.run(items, name='M661-baseline')
        m66.audit.audit(first)
        second = m66.baseline.run(first)
        m66.audit.audit(second)
        previous = m66.run(second)
    job = run(previous)
    m66.module('compare_m661').compare(job)
    print(job/'work/comparison.json')


if __name__ == '__main__':
    main()
