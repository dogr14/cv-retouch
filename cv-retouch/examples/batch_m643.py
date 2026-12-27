"""Assemble the restricted worker and run the M6.4.2 comparison cohort."""
import argparse
import ast
import json
from pathlib import Path
import changzhao as cz
from changzhao.run import digest, execute


def read(path):
    return json.loads(path.read_text('utf8'))


def assemble():
    root = Path(__file__).parent
    modules = ['import changzhao as cz']
    # Freeze prior, independently tested primitives alongside the new modules.
    for name, funcs in [('pose_m641', ['reliable','_pose_read']),
                        ('recover_m642', ['native_box','supported_face']),
                        ('stability_m642', ['check_output'])]:
        source = (root/(name+'.py')).read_text('utf8')
        functions = {n.name:n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
        modules.extend(ast.get_source_segment(source, functions[f]) for f in funcs)
    for name in ('mask_m641','yunet_m643','subjects_m643','mesh_m643','detail_m643','protection_m643'):
        modules.append((root/(name+'.py')).read_text('utf8'))
    code = '\n\n'.join(modules)
    compile(code,'trial.py','exec')
    return code


def run(baseline, pilot):
    base = baseline/'work'
    ev = read(base/'evaluation.json')
    rows = ev['rows']
    if not ev['ok'] or len({r['input_sha256'] for r in rows}) != 44:
        raise ValueError('Expected audited M6.4.2 job')
    script = assemble()
    job = cz.project.create('M643-pilot' if pilot else 'M643-protection')
    task = job/'work/trial.py'
    task.write_text(script,'utf8')
    frozen = digest(task)
    if pilot:
        rows = [rows[i-1] for i in (7, 18, 3, 29, 37, 43)]
    cohort = []
    for row in rows:
        record = read(base/row['round']/'round.json')
        cohort.append(dict(group=row['group'], previous=row['state'],
                           source=record['source'], input_sha256=row['input_sha256']))
    (job/'work/cohort.json').write_text(json.dumps(cohort,indent=2),'utf8')
    replay = None
    for item in cohort:
        path = Path(item['source'])
        if digest(path)!=item['input_sha256'] or digest(task)!=frozen:
            raise ValueError('Worker or image changed')
        folder = execute(job,path.stem,task,path,[])
        report = read(folder/'result/report.json')
        if report['state']=='candidate' and replay is None:
            replay = folder
    if not pilot:
        if not replay:
            raise RuntimeError('No candidate')
        record = read(replay/'round.json')
        execute(job,'replay',replay/'task.py',record['source'],[],record)
    print(job)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--pilot',action='store_true')
    args = parser.parse_args()
    run(cz.project.open(args.baseline), args.pilot)
