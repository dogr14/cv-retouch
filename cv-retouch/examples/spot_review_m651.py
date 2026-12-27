"""Build and verify a separate review project for an existing M6.5.1 job."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest, execute


def module(name):
    spec = importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


audit = module('audit_m65')
require, read = audit.require, audit.read


def write(path, data):
    with path.open('x',encoding='utf8') as out:
        json.dump(data,out,ensure_ascii=False,indent=2,allow_nan=False)


def verify_pixels(original,base,trial,weight,x,y,r):
    """Validate the local preview independently of the worker's lighting model."""
    dy,dx = np.ogrid[:weight.shape[0],:weight.shape[1]]
    permitted = ((dx-x)**2+(dy-y)**2 < (1.45*r)**2) & (weight>.15)
    extra = audit.validate_delta(base,trial,permitted)
    total = audit.validate_delta(original,trial,weight>0)
    require(extra.min()>=0 and extra.max()<=7,'Unbounded local lift')
    # Derive a compact coverage overlay from the decoded output. Each run is
    # relative to the point center, in native pixels, with an exclusive end.
    steps = np.diff(np.pad((extra>0).astype('int8'),((0,0),(1,1))),axis=1)
    starts = np.argwhere(steps==1)
    ends = np.argwhere(steps==-1)
    runs = [[int(left)-x,int(line)-y,int(right-left)]
            for (line,left),(_,right) in zip(starts,ends,strict=True)]
    return dict(changed=int(np.count_nonzero(extra)),lift=int(extra.max()),
                total_max=int(np.abs(total).max()),pixel_hash=hashlib.sha256(trial).hexdigest(),runs=runs)


def verify_round(folder, ticket, row, worker):
    record = read(folder/'round.json')
    require(record['args']==[str(ticket),digest(ticket)] and
            record['input_sha256']==row['input_sha256'] and
            digest(folder/'task.py')==worker==record['script_sha256'],'Wrong proof round')
    sources = read(ticket)['files']
    for entry in sources.values():
        require(digest(Path(entry['path']))==entry['sha256'],'Changed proof input')
    with np.load(sources['guards']['path'],allow_pickle=False) as guards:
        weights = guards['weights']
    report = row['report']
    u,v,_,_ = report['patch_xyxy']
    expected = [(i,p) for i,p in enumerate(report['spots']['points']) if not p['applied']]
    result = folder/'result'
    manifest = read(result/'previews.json')
    require(len(expected)==len(manifest),'Missing spot')
    verified = {}
    for (index,p),item in zip(expected,manifest):
        x,y,r = u+p['x'],v+p['y'],p['radius']
        h,w = weights.shape
        margin = max(72,2*r+1)
        a,b,c,d = max(0,x-margin),max(0,y-margin),min(w,x+margin+1),min(h,y+margin+1)
        require(item['index']==index and item['box']==[a,b,c,d] and set(item['levels'])==set(audit.LEVELS),
                'Wrong location or strength')
        def crop(name):
            with Image.open(sources[name]['path']) as img:
                return np.asarray(img.crop((a,b,c,d)))
        original = crop('original')
        verified[index] = dict(x=x-a,y=y-b,levels={})
        for level in audit.LEVELS:
            name = f'point-{index+1}-{level}.png'
            trial = audit.decode(result/name)
            stats = verify_pixels(original,crop(level),trial,weights[b:d,a:c],x-a,y-b,r)
            require(item['levels'][level]==dict(file=name,changed=stats['changed'],lift=stats['lift']),
                    'Wrong local preview statistics')
            verified[index]['levels'][level] = dict(file=name,**stats)
    require(len(list(result.glob('*.png')))==3*len(expected),'Unexpected images in preview job')
    return verified


def build(source):
    cv.setNumThreads(2)
    work = source/'work'
    evaluation = read(work/'evaluation.json')
    cohort = read(work/'cohort.json')
    frozen = cohort['script_sha256']
    require(evaluation['ok'] and evaluation['summary']['worker']==frozen==digest(work/'skin.py')
            and digest(work/'evaluation.json')==read(work/'paired.json')['evaluation_sha256'],
            'Run the M6.5.1 audit and comparison first')
    records = list(zip(evaluation['rows'],cohort['samples'],strict=True))
    for i,(row,entry) in enumerate(records,1):
        require(row['round']==f'{i:03d}-skin{i}' and row['report']['version']=='M6.5.1'
                and row['input_sha256']==entry['input_sha256'],'Mismatched cohort')
    job = cz.project.create('M651-spot-review')
    print('Review project',job,flush=True)
    out = job/'work'
    script = out/'preview.py'
    shutil.copyfile(Path(__file__).with_name('spot_preview_m651.py'),script)
    worker = digest(script)
    # This verbatim copy lets the read-only feedback CLI validate the same
    # exports against either job. Render paths still refer to the source job.
    shutil.copyfile(work/'evaluation.json',out/'evaluation.json')
    previews = {}
    replay = None
    for i,(row,entry) in enumerate(records,1):
        if row['state']!='candidate' or not any(not p['applied'] for p in row['report']['spots']['points']):
            continue
        name = row['round']
        folder = work/name
        require(audit.audit_row(folder,entry,frozen)==row,'Source audit no longer matches '+name)
        files = {k:folder/'result'/(k+'.png') for k in ('original',*audit.LEVELS)}
        files.update(guards=Path(entry['evidence']).parent/'guards.npz',report=folder/'result/report.json')
        ticket = out/('ticket-'+name+'.json')
        write(ticket,dict(input_sha256=row['input_sha256'],round=name,
                          files={k:dict(path=str(p),sha256=digest(p)) for k,p in files.items()}))
        trial = execute(job,'point'+str(i),script,entry['source'],[str(ticket),digest(ticket)])
        points = verify_round(trial,ticket,row,worker)
        previews[name] = dict(round=trial.name,points=points)
        if replay is None:
            replay = trial,ticket,row
    repeated = None
    if replay is not None:
        trial,ticket,row = replay
        saved = read(trial/'round.json')
        new = execute(job,'repeat',trial/'task.py',saved['source'],saved['args'],saved)
        require(verify_round(new,ticket,row,worker)==previews[row['round']]['points'],'Preview replay differs')
        repeated = row['round']
    items = [level for face in previews.values() for p in face['points'].values()
             for level in p['levels'].values()]
    stats = dict(images=len(previews),points=len(items)//3,tiles=len(items),
                 changed_tiles=sum(p['changed']>0 for p in items),
                 max_lift=max((p['lift'] for p in items),default=0),
                 total_max=max((p['total_max'] for p in items),default=0),
                 replay=repeated)
    require(digest(out/'evaluation.json')==digest(work/'evaluation.json'),'Changed audit during run')
    write(out/'preview-audit.json',dict(ok=True,source=str(source),worker=worker,
          evaluation_sha256=digest(work/'evaluation.json'),summary=stats,previews=previews))
    print(stats,flush=True)
    return job


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='Audited M6.5.1 skin project')
    args = parser.parse_args()
    print(module('review_m651').generate(build(cz.project.open(args.source))))
