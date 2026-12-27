"""Decode M6.5 renders, compare to frozen masks and verify a separate replay."""
import argparse
from collections import Counter
from pathlib import Path
import hashlib
import json
import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest

LEVELS = dict(light=.42, balanced=.73, strong=1.)
LOCKS = {'brows','eyes','irises','nose','lips','boundary','other_faces','non_skin',
         'strands','lines','pigment','glints'}


def require(test, message):
    if not test:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text('utf8'))


def decode(path):
    with Image.open(path) as image:
        require(image.format=='PNG' and image.mode in ('RGB','RGBA'), 'Unexpected color mode')
        return np.asarray(image)


def bands(rgb, weight, d):
    """Fixed, masked difference-of-Gaussians measurement on core support."""
    y = cv.cvtColor(rgb[...,:3].astype('f'), cv.COLOR_RGB2GRAY)
    def normalized(sigma):
        def blur(x):
            return cv.GaussianBlur(x,(0,0),sigma)
        return blur(y*weight)/np.maximum(blur(weight),1e-6)
    fine = normalized(float(np.clip(.004*d,.65,2.5)))
    coarse = normalized(float(np.clip(.04*d,2.,18.)))
    core = weight>.35
    return [float(np.sqrt(np.mean(v[core]**2))) for v in (y-fine,fine-coarse)]


def ratios(a, b):
    return {key:round(v/u,5) if u>.05 else None
            for key,u,v in zip(('texture_ratio','tone_ratio'), a,b)}


def validate_delta(original, current, allowed):
    require(current.shape==original.shape, 'Dimensions changed')
    require(np.array_equal(original[...,3:],current[...,3:]),'Alpha changed')
    diff = current[...,:3].astype(np.int16)-original[...,:3]
    require(np.array_equal(diff[...,0],diff[...,1]) and
            np.array_equal(diff[...,1],diff[...,2]), 'Unequal channel shifts')
    shift = diff[...,0]
    require(not shift[~allowed].any(), 'Protected pixel changed')
    if current.shape[2]==4:
        require(not shift[original[...,3]!=255].any(),'Translucent pixel changed')
    require(np.abs(shift).max()<=14,'Excessive correction')
    require(not ((current==255)&(original!=255)).any() and
            not ((current==0)&(original!=0)).any(), 'New clipping')
    return shift


def check_rendered(result, entry, report, ref, evidence):
    image = cz.load(entry['source'])
    x,y,r,b = ref['roi_xyxy']
    turn = ref['quarter_turn']
    original = np.rot90(image[y:b,x:r],turn).copy()
    require(np.array_equal(original,decode(result/'original.png')), 'Original crop changed')
    require(ref['roi_xyxy']==report['roi_xyxy'] and turn==report['quarter_turn'], 'Crop changed')
    with Image.open(evidence/'allowed.png') as mask:
        require(mask.size==image.shape[1::-1] and mask.mode=='L','Wrong support dimensions')
        allowed = np.rot90(np.asarray(mask.crop((x,y,r,b)))==255,turn)
        pw,ph = ref['preview_wh']
        for person in ref['subjects']:
            if person['id']!=report['chosen']:
                a,c,w,h = person['lock_box']
                rect = (a*mask.width//pw,c*mask.height//ph,
                        -(-(a+w)*mask.width//pw),-(-(c+h)*mask.height//ph))
                require(mask.crop(rect).getbbox() is None, 'Non-target face editable')
    with np.load(evidence/'guards.npz',allow_pickle=False) as pack:
        require(set(ref['masks'])==LOCKS, 'Incomplete guards')
        weight = pack['weights']
        require(weight.shape==allowed.shape and np.isfinite(weight).all() and
                weight.min()>=0 and weight.max()<=1 and not weight[~allowed].any(),'Invalid weights')
        for key in LOCKS:
            lock = pack[key]
            require(lock.dtype==bool and lock.shape==weight.shape and
                    int(lock.sum())==ref['masks'][key] and not (allowed & lock).any(), 'Bad lock '+key)
    u,v,xx,yy = report['patch_xyxy']
    inside = np.s_[v:yy,u:xx]
    support = allowed & (weight>0)
    require(int(support[inside].sum()) == int(support.sum()), 'Cropped support')
    d = ref['pose']['eye_px']
    original_bands = bands(original[inside],weight[inside],d)
    require(decode(result/'maps.png').shape[:2]==weight.shape,'Map dimensions')
    with np.load(result/'corrections.npz',allow_pickle=False) as data:
        for key in ('frequency','spots','confidence','dodge','under_eye','folds','shoulder','peak'):
            field = data[key]
            require(field.shape==weight[inside].shape and np.isfinite(field).all() and
                    not field[~support[inside]].any(), 'Invalid correction map '+key)
        peak = data['peak']
        require(np.max(np.abs(peak))<=14,'Excessive planned delta')
        under_eye = data['under_eye']>.1
        folds = data['folds']>.1
        spot = data['confidence']>.1
    metrics = {}
    previous = None
    for name, factor in LEVELS.items():
        current = decode(result/(name+'.png'))
        shift = validate_delta(original,current,support)
        require(np.array_equal(shift[inside], np.rint(factor*peak)), 'Render differs from plan')
        require(previous is None or (np.abs(shift)>=np.abs(previous)).all(), 'Strength order')
        previous = shift
        image[y:b,x:r] = np.rot90(current,-turn)
        # Hash decoded full-resolution pixels against the untouched original plus verified crop.
        expected = hashlib.sha256(image).hexdigest()
        native = decode(result/('portrait_'+name+'.png'))
        require(native.shape==image.shape and hashlib.sha256(native).hexdigest()==expected,
                'Change outside crop or mismatch with preview')
        del native
        changed = int(np.count_nonzero(shift))
        maximum = int(np.abs(shift).max())
        require(report['levels'][name]==dict(strength=factor,changed=changed,max_delta=maximum,
                                              pixel_hash=expected), 'Incorrect variant report')
        metrics[name] = dict(changed=changed,max_delta=maximum,protected_changes=0,
                             avg_abs=round(float(np.abs(shift[weight>.35]).mean()),4),
                             lift=int((shift>0).sum()),burn=int((shift<0).sum()),
                             under_eye_lift=int((shift[inside][under_eye]>0).sum()),
                             fold_lift=int((shift[inside][folds]>0).sum()),
                             spot_lift=int((shift[inside][spot]>0).sum()),
                             **ratios(original_bands,bands(current[inside],weight[inside],d)))
    require(metrics['strong']['changed']>0,'Empty candidate')
    return metrics


def audit_row(folder,entry,frozen):
    result = folder/'result'
    record = read(folder/'round.json')
    require(record['args']==[entry['evidence'],entry['sha256']] and record['source']==entry['source']
            and digest(Path(entry['source']))==entry['input_sha256']==record['input_sha256']
            and digest(folder/'task.py')==record['script_sha256']==frozen, 'Round mismatch')
    path = Path(entry['evidence'])
    require(digest(path)==entry['sha256'],'Stale evidence')
    ticket = read(path)
    for key in ('input_sha256','subject','group','state'):
        require(ticket[key]==entry[key],'Cohort mismatch')
    for name, sha in ticket['files'].items():
        require(digest(path.parent/name)==sha, 'Changed protection file')
    require(digest(result/'subjects.png')==ticket['files']['subjects.png'],'Subject preview changed')
    report = read(result/'report.json')
    ref = read(path.parent/'report.json')
    state = report['state']
    require(report['previous']==ref['state']==entry['state'] and
            report['chosen']==ref['chosen']==entry['subject'], 'Wrong subject or state')
    metrics = {}
    if state=='candidate':
        require(ref['state']=='candidate','Skipped subject edited')
        metrics = check_rendered(result,entry,report,ref,path.parent)
    else:
        require((state==ref['state'] and state.startswith('skip_')) or
                (state=='skip_no_change' and ref['state']=='candidate'), 'Unexpected skip')
        require(not any(result.glob('portrait_*.png')), 'Portrait on skipped input')
    print(folder.name,state,flush=True)
    return dict(round=folder.name,source=Path(entry['source']).name,group=entry['group'],
                input_sha256=entry['input_sha256'], state=state, report=report, metrics=metrics)


def audit(job):
    cv.setNumThreads(2)
    work = job/'work'
    cohort = read(work/'cohort.json')
    frozen = digest(work/'skin.py')
    require(frozen==cohort['script_sha256'],'Worker changed')
    items = cohort['samples']
    manifests = sorted(work.glob('*/round.json'))
    require(items and len(manifests)==len(items)+1,'Expected full cohort and one replay')
    rows = [audit_row(path.parent,entry,frozen) for path,entry in zip(manifests,items)]
    index = next((i for i,r in enumerate(rows) if r['state']=='candidate'),len(items)-1)
    repeat = audit_row(manifests[-1].parent,items[index],frozen)
    require(dict(repeat,round=rows[index]['round'])==rows[index],'Replay differs')
    summary = dict(worker=frozen, replay=rows[index]['round'],
                   groups={g:dict(Counter(r['state'] for r in rows if r['group']==g))
                           for g in sorted({r['group'] for r in rows})})
    data = dict(ok=True,summary=summary,rows=rows)
    (work/'evaluation.json').write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),'utf8')
    print(summary,flush=True)
    return data


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    audit(cz.project.open(parser.parse_args().job))
