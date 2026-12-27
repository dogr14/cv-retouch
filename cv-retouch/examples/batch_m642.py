"""Freeze one restricted worker and compare a baseline with disjoint album samples."""
import argparse
import json
from pathlib import Path
import shutil
import changzhao as cz
from changzhao.run import digest, execute


def read(path):
    return json.loads(path.read_text('utf8'))


def assemble():
    root = Path(__file__).parent
    files = ('pose_m641', 'mask_m641', 'orientation_m641', 'detect_m642',
             'recover_m642', 'stability_m642')
    code = '\n\n'.join((root / (name+'.py')).read_text('utf8') for name in files)
    compile(code, 'trial.py', 'exec')
    return code


def batch(baseline, album):
    code = assemble()
    if not read(baseline/'work/audit.json')['ok']:
        raise ValueError('Baseline not audited')
    items = {}
    for manifest in sorted((baseline/'work').glob('*/round.json')):
        record = read(manifest)
        source = Path(record['source'])
        key = record['input_sha256']
        if digest(source) != key:
            raise ValueError(f'Changed source {source}')
        items.setdefault(key, (source, 'baseline'))
    if len(items) != 32:
        raise ValueError('Expected 32 baseline inputs')
    extras = {digest(p): p for p in sorted(album.rglob('*.jpg'))}
    selected = sorted(extras.keys() - items.keys())[:12]
    if len(selected) != 12:
        raise ValueError('Need 12 distinct unseen JPEGs')
    job = cz.project.create('M642-multiscale')
    task = job/'work/trial.py'
    task.write_text(code, 'utf8')
    frozen = digest(task)
    (job/'inputs').mkdir()
    for key in selected:
        path = job/'inputs'/('album_' + extras[key].stem.split('_')[-1] + '_' + key[:8] + '.jpg')
        with extras[key].open('rb') as source, path.open('xb') as target:
            shutil.copyfileobj(source, target)
        items[key] = (path, 'holdout')
    cohort = [dict(input_sha256=k, group=g, source=p.name) for k,(p,g) in items.items()]
    (job/'work/cohort.json').write_text(json.dumps(cohort, indent=2), 'utf8')
    replay = None
    for key, (path, group) in items.items():
        if digest(task) != frozen or digest(path) != key:
            raise ValueError('Worker or input changed')
        folder = execute(job, path.stem, task, path, [])
        report = read(folder/'result/report.json')
        print(group, path.name, report['state'], report.get('recovery', {}).get('retry_reason'), flush=True)
        if report['state'] == 'candidate' and (replay is None or 'recovery' in report):
            replay = folder
    if replay is None:
        raise RuntimeError('No candidate to replay')
    record = read(replay/'round.json')
    execute(job, 'replay', replay/'task.py', record['source'], [], record)
    return job


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('album', type=Path)
    args = parser.parse_args()
    print(batch(cz.project.open(args.baseline), args.album.resolve(strict=True)))
