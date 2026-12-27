"""Select one subject in one prior automatic trial. Each run has a new output directory."""
import argparse
from pathlib import Path
import json
import changzhao as cz
from changzhao.run import digest, execute


def select(job, name, number):
    work = job/'work'
    old = (work/name).resolve(strict=True)
    if old.parent != work or old.name != name:
        raise ValueError('Expected a round name within the given job')
    manifest = json.loads((old/'round.json').read_text('utf8'))
    report = json.loads((old/'result/report.json').read_text('utf8'))
    if manifest['args'] or not any(s['id']==number and s['eligible'] for s in report['subjects']):
        raise ValueError('Select an eligible ID from an automatic round')
    task = work/'trial.py'
    source = Path(manifest['source'])
    if digest(task) != manifest['script_sha256'] or digest(source) != manifest['input_sha256']:
        raise ValueError('Original or worker has changed')
    # Create a separate job to avoid racing baseline enumeration or overwriting the old audit.
    new = cz.project.create('M643-select')
    new_task = new/'work/trial.py'
    new_task.write_bytes(task.read_bytes())
    first = execute(new, 'subject-'+str(number), new_task, source, [str(number)])
    after = json.loads((first/'result/report.json').read_text('utf8'))
    def numbering(r):
        return [(s['id'],s['native'],s['lock_box']) for s in r['subjects']]
    if numbering(after) != numbering(report) or after['chosen'] != number:
        raise RuntimeError('Subject list changed during selection, do not use this result')
    replay = json.loads((first/'round.json').read_text('utf8'))
    execute(new, 'repeat', first/'task.py', source, replay['args'], replay)
    print(new)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('round')
    parser.add_argument('id', type=int)
    opts = parser.parse_args()
    select(cz.project.open(opts.job), opts.round, opts.id)
