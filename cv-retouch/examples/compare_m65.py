"""Measure M6.4.3 and M6.5 at the same coordinates, with the same band filters."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
from statistics import median

import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


spec = importlib.util.spec_from_file_location('audit_m65', Path(__file__).with_name('audit_m65.py'))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def summarize(rows):
    def median_valid(values):
        values = [v for v in values if v is not None]
        return round(median(values), 6) if values else None

    levels = {}
    for level in ('m643', *audit.LEVELS):
        scores = [r['levels'][level] for r in rows]
        levels[level] = {
            'max_delta': max((s['max_delta'] for s in scores), default=None),
            **{key:median_valid(s[key] for s in scores) for key in ('texture_ratio','tone_ratio','avg_abs')}
        }
    return dict(count=len(rows), distinct_triplets=sum(r['distinct'] for r in rows),
                suspected_spots=sum(r['spots'] for r in rows), levels=levels)


def measure(work, entry, row):
    path = Path(entry['evidence'])
    audit.require(digest(path)==entry['sha256'], 'Evidence changed')
    ticket = audit.read(path)
    folder = path.parent
    for key in ('report.json', 'guards.npz'):
        audit.require(digest(folder/key)==ticket['files'][key], 'Protection data changed')
    ref = audit.read(folder/'report.json')
    report = row['report']
    audit.require(ref['chosen']==report['chosen']==ticket['subject'] and
                  ticket['input_sha256']==row['input_sha256'], 'Inconsistent subject')
    old = audit.decode(Path(ticket['origin'])/'result/portrait.png')
    audit.require(hashlib.sha256(old).hexdigest()==ref['pixel_hash'], 'Previous candidate changed')
    x,y,r,b = ref['roi_xyxy']
    upright = np.rot90(old[y:b,x:r],ref['quarter_turn']).copy()
    del old
    result = work/row['round']/'result'
    source = audit.decode(result/'original.png')
    with np.load(folder/'guards.npz',allow_pickle=False) as pack:
        w = pack['weights']
    audit.require(source.shape==upright.shape and not np.any(source[w==0]!=upright[w==0]),
                  'Previous candidate does not match support')
    u,v,end_x,end_y = report['patch_xyxy']
    sl = np.s_[v:end_y,u:end_x]
    def bands(image):
        return audit.bands(image[sl],w[sl],ref['pose']['eye_px'])
    before = bands(source)
    delta = np.abs(upright[...,:3].astype(np.int16)-source[...,:3])
    previous = dict(max_delta=int(delta.max()),avg_abs=round(float(delta[w>.35].mean()),4),
                    **audit.ratios(before,bands(upright)))
    Image.fromarray(upright).save(work/'comparison'/(row['round']+'.png'))
    hashes = {report['levels'][k]['pixel_hash'] for k in audit.LEVELS}
    return dict(round=row['round'],source=row['source'],subject=report['chosen'],group=row['group'],
                distinct=len(hashes)==3,spots=report['spots']['regions'],
                levels=dict(m643=previous,**row['metrics']))


def compare(job):
    cv.setNumThreads(2)
    work = job/'work'
    verified = audit.read(work/'evaluation.json')
    cohort = audit.read(work/'cohort.json')
    audit.require(verified['ok'] and verified['summary']['worker']==cohort['script_sha256'],
                  'Run the independent audit first')
    (work/'comparison').mkdir(exist_ok=True)
    rows = []
    for i,(entry,row) in enumerate(zip(cohort['samples'],verified['rows'],strict=True),1):
        audit.require(row['round']==f'{i:03d}-skin{i}' and row['group']==entry['group']
                      and row['input_sha256']==entry['input_sha256'], 'Mismatched round')
        if row['state']=='candidate':
            rows.append(measure(work,entry,row))
    groups = {g:summarize([r for r in rows if r['group']==g])
              for g in sorted({s['group'] for s in cohort['samples']})}
    data = dict(all=summarize(rows), groups=groups, rows=rows,
                evaluation_sha256=digest(work/'evaluation.json'))
    (work/'comparison.json').write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),'utf8')
    print(data['all'])
    return data


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    compare(cz.project.open(parser.parse_args().job))
