"""Run the M6.4.3 workflow on a single read-only input, with optional selection."""
import argparse
import importlib.util
import json
from pathlib import Path
import changzhao as cz
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    instance = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(instance)
    return instance


def single(source, subject):
    batch = module('batch_m643')
    audit = module('audit_m643')
    if subject is not None and subject < 1:
        raise ValueError('Subject numbering starts at 1')
    job = cz.project.create('M643-single')
    worker = job/'work/trial.py'
    worker.write_text(batch.assemble(),'utf8')
    first = execute(job,'proof',worker,source,[] if subject is None else [str(subject)])
    record = batch.read(first/'round.json')
    report = batch.read(first/'result/report.json')
    if subject is not None and report['chosen'] != subject:
        raise ValueError(f"Subject unavailable. Inspect {first/'result/subjects.png'}")
    execute(job,'repeat',first/'task.py',source,record['args'],record)
    rows = audit.verify(job, digest(worker))
    (job/'work/single-audit.json').write_text(json.dumps(rows, indent=2), 'utf8')
    print(first/'result')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--subject',type=int)
    args = parser.parse_args()
    single(args.source.resolve(strict=True), args.subject)
