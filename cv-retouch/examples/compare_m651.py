"""Compare matched M6.5 / M6.5.1 levels on identical, audited skin support."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
from statistics import median

import cv2 as cv
import numpy as np
import changzhao as cz
from changzhao.run import digest

spec = importlib.util.spec_from_file_location('audit_m65',Path(__file__).with_name('audit_m65.py'))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
require, read = audit.require, audit.read


def spot_evidence(report, result, weight):
    detail = report['spots']
    points = detail['points']
    require(detail['regions']==len(points)<=6, 'Incorrect region count')
    x0,y0,x1,y1 = report['patch_xyxy']
    active = weight[y0:y1,x0:x1]>0
    with np.load(result/'corrections.npz',allow_pickle=False) as data:
        confidence = data['confidence']
        spots = data['spots']
    require(spots.shape==confidence.shape==active.shape and np.isfinite(confidence).all()
            and confidence.min()>=0 and confidence.max()<=1 and np.isfinite(spots).all()
            and spots.min()>=0 and not spots[~active].any() and not confidence[~active].any(),
            'Invalid spot evidence')
    require(bool(points)==bool(confidence.any()) and len({(p['x'],p['y']) for p in points})==len(points),
            'Inconsistent spot coordinates')
    for p in points:
        x,y = p['x'],p['y']
        require(type(x) is int and type(y) is int and 0<=x<active.shape[1] and 0<=y<active.shape[0]
                and active[y,x] and confidence[y,x]>0 and 0<=p['score']<=1 and type(p['applied']) is bool
                and bool(spots[y,x]>0)==p['applied'], 'Spot action mismatch')
    applied = sum(p['applied'] for p in points)
    require(bool(applied)==bool(spots.any()), 'Unexpected spot correction')
    return dict(suggested=len(points),applied=applied,review_only=len(points)-applied)


def stats(original, current, weight, metrics):
    diff = audit.validate_delta(original,current,weight>0)
    values = np.abs(diff[weight>.35])
    require(values.size and round(float(values.mean()),4)==metrics['avg_abs']
            and int(np.abs(diff).max())==metrics['max_delta'], 'Metric mismatch')
    return {**metrics,'fraction_ge3':round(float(np.mean(values>=3)),6)}


def measure(old, work, prior, row, sample):
    name = row['round']
    report = row['report']
    ref = prior['report']
    require(all(report[k]==ref[k] for k in ('chosen','patch_xyxy','roi_xyxy','quarter_turn','eye_px')),
            'Mismatched support')
    prev = old/name/'result'
    now = work/name/'result'
    original = audit.decode(now/'original.png')
    require(np.array_equal(original,audit.decode(prev/'original.png')), 'Original crop mismatch')
    evidence = Path(sample['evidence']).parent
    with np.load(evidence/'guards.npz',allow_pickle=False) as pack:
        w = pack['weights']
    spots = spot_evidence(report,now,w)
    image = cz.load(sample['source'])
    x,y,r,b = report['roi_xyxy']
    turn = report['quarter_turn']
    levels = {}
    for level in audit.LEVELS:
        before = audit.decode(prev/(level+'.png'))
        after = audit.decode(now/(level+'.png'))
        for pixels,info in ((before,ref),(after,report)):
            image[y:b,x:r] = np.rot90(pixels,-turn)
            require(hashlib.sha256(image).hexdigest()==info['levels'][level]['pixel_hash'],
                    'Candidate does not match audited pixels')
        a = stats(original,before,w,prior['metrics'][level])
        z = stats(original,after,w,row['metrics'][level])
        levels[level] = dict(previous=a,current=z,changed_vs_previous=int(np.sum(before[...,0]!=after[...,0])))
        shutil.copyfile(prev/(level+'.png'),work/'paired'/(name+'-'+level+'.png'))
    return dict(round=name,source=row['source'],group=row['group'],subject=report['chosen'],
                previous_regions=ref['spots']['regions'],spots=spots,levels=levels)


def summarize(rows):
    def middle(values):
        numeric = [n for n in values if n is not None]
        return round(median(numeric),6) if numeric else None
    levels = {}
    for level in audit.LEVELS:
        pairs = [r['levels'][level] for r in rows]
        record = dict(increased=sum(p['current']['fraction_ge3']>p['previous']['fraction_ge3'] for p in pairs),
                      changed=sum(p['changed_vs_previous']>0 for p in pairs))
        for version in ('previous','current'):
            record[version] = {k:middle(p[version][k] for p in pairs)
                               for k in ('avg_abs','fraction_ge3','texture_ratio','tone_ratio')}
            record[version]['max_delta'] = max((p[version]['max_delta'] for p in pairs), default=None)
        levels[level] = record
    return dict(count=len(rows),previous_regions=sum(r['previous_regions'] for r in rows),
                spot_images=sum(r['spots']['suggested']>0 for r in rows),
                spots={k:sum(r['spots'][k] for r in rows) for k in ('suggested','applied','review_only')},
                levels=levels)


def compare(job):
    cv.setNumThreads(2)
    work = job/'work'
    cohort = read(work/'cohort.json')
    old = cz.project.open(Path(cohort['previous']))/'work'
    require(digest(old/'evaluation.json')==cohort['previous_sha256'],'M6.5 audit changed')
    verified = read(work/'evaluation.json')
    previous = read(old/'evaluation.json')
    require(previous['ok'] and verified['ok'] and verified['summary']['worker']==cohort['script_sha256'],
            'Both audits must pass')
    (work/'paired').mkdir(exist_ok=True)
    rows = []
    old_samples = read(old/'cohort.json')['samples']
    for i,(ref,row,entry,sample) in enumerate(zip(previous['rows'],verified['rows'],old_samples,
                                                   cohort['samples'],strict=True),1):
        require(ref['round']==row['round']==f'{i:03d}-skin{i}' and
                ref['report']['version']=='M6.5' and row['report']['version']=='M6.5.1' and
                ref['report']['chosen']==row['report']['chosen'] and
                all(row[k]==ref[k] for k in ('source','input_sha256','group','state')) and
                entry['sha256']==sample['sha256']==digest(Path(sample['evidence'])), 'Wrong pairing')
        if row['state']=='candidate':
            rows.append(measure(old,work,ref,row,sample))
    data = dict(all=summarize(rows),evaluation_sha256=digest(work/'evaluation.json'),rows=rows,
                groups={group:summarize([r for r in rows if r['group']==group])
                        for group in sorted({s['group'] for s in cohort['samples']})})
    (work/'paired.json').write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),'utf8')
    print(data['all'],flush=True)
    return data


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    compare(cz.project.open(parser.parse_args().job))
