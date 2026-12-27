"""Restricted M6.5 trial using a digest-bound M6.4.3 face analysis."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


def load_protection(src, path, checksum):
    if digest(path) != checksum:
        raise ValueError('Evidence manifest changed')
    record = json.loads(path.read_text('utf8'))
    if digest(src) != record['input_sha256']:
        raise ValueError('Face masks belong to another source')
    for name, sha in record['files'].items():
        if digest(path.parent/name) != sha:
            raise ValueError('Evidence changed: '+name)
    report = json.loads((path.parent/'report.json').read_text('utf8'))
    if report['state'] != record['state'] or report['chosen'] != record['subject']:
        raise ValueError('Selection mismatch')
    return report


def read_face(folder, source, ref):
    x,y,r,b = ref['roi_xyxy']
    turn = ref['quarter_turn']
    if not (0<=x<r<=source.shape[1] and 0<=y<b<=source.shape[0] and turn in (-1,0,1,2)):
        raise ValueError('Invalid orientation or crop')
    upright = np.rot90(source[y:b,x:r], turn).copy()
    with Image.open(folder/'allowed.png') as mask:
        if mask.size != source.shape[1::-1] or mask.mode!='L':
            raise ValueError('Wrong mask size or mode')
        allowed = np.rot90(np.asarray(mask.crop((x,y,r,b)))==255,turn)
    with np.load(folder/'guards.npz', allow_pickle=False) as pack:
        w = pack['weights'].astype('f')
        p = pack['points68']
        if w.shape!=upright.shape[:2] or w[~allowed].any():
            raise ValueError('Mask outside approved area')
        if upright.shape[2]==4 and w[upright[...,3]!=255].any():
            raise ValueError('Transparent support')
        for key,count in ref['masks'].items():
            lock = pack[key]
            if lock.dtype!=bool or lock.shape!=w.shape or int(lock.sum())!=count or w[lock].any():
                raise ValueError('Invalid protection: '+key)
    d = float(np.linalg.norm(p[36:42].mean(0)-p[42:48].mean(0)))
    if abs(d-ref['pose']['eye_px'])>.01:
        raise ValueError('Inconsistent landmarks')
    return upright, w, p, d


def visualization(rgb, fields, weight):
    layer = rgb.astype('f')*.54
    signal = fields['peak']
    for hue, alpha in [([26,224,218], np.clip(signal/4,0,1)),
                       ([174,115,243], np.clip(-signal/3,0,1)),
                       ([255,167,54], np.clip(fields['confidence']*weight*1.6,0,1))]:
        layer += (np.array(hue,dtype='f')-layer)*alpha[...,None]
    return np.rint(layer).astype('uint8')


def run_skin(src, ticket, checksum):
    cv.setNumThreads(2)
    ref = load_protection(src, ticket, checksum)
    shutil.copyfile(ticket.parent/'subjects.png', 'subjects.png')
    info = dict(source=src.name, chosen=ref['chosen'], previous=ref['state'],
                selection=ref['selection'], version='M6.5')
    def done(state):
        info['state'] = state
        with Path('report.json').open('x', encoding='utf8') as stream:
            json.dump(info,stream,ensure_ascii=False,indent=2,allow_nan=False)
        print(src.name,state,flush=True)
    if ref['state'].startswith('skip_'):
        return done(ref['state'])
    if ref['state']!='candidate' or ref['mesh']['reason']!='verified':
        raise ValueError('Missing verified face')
    source = cz.load(src)
    upright, w, p, d = read_face(ticket.parent, source, ref)
    x,y,r,b = ref['roi_xyxy']
    turn = ref['quarter_turn']
    info.update(roi_xyxy=[x,y,r,b], quarter_turn=turn, eye_px=d)
    # Process only the support plus a margin. Coordinates below are relative
    # to this upright working area. Save the full native face crop for review.
    xx,yy,ww,hh = cv.boundingRect((w>0).astype(np.uint8))
    margin = max(12,round(.34*d))
    u,v = max(0,xx-margin),max(0,yy-margin)
    right,bottom = min(w.shape[1],xx+ww+margin),min(w.shape[0],yy+hh+margin)
    sl = np.s_[v:bottom,u:right]
    patch = upright[sl]
    fields,stats = skin_plan(patch[...,:3],w[sl],d,p-[u,v])
    info.update(stats, patch_xyxy=[u,v,right,bottom], levels={})
    np.savez_compressed('corrections.npz', **fields)
    if not (np.abs(fields['peak'])>=.5).any():
        return done('skip_no_change')
    cz.save(upright,'original.png')
    overlay = np.rint(upright[...,:3]*.54).astype('uint8')
    overlay[sl] = visualization(patch[...,:3],fields,w[sl])
    cz.save(overlay, 'maps.png')
    thumbs = [cz.preview(upright,size=360)]
    for name, strength in STRENGTHS.items():
        out = upright.copy()
        out[sl] = render_skin(patch,fields['peak'],strength)
        delta = cv.absdiff(out, upright).max(axis=2)
        if delta[w<=0].any():
            raise ValueError('Change outside positive weight')
        source[y:b,x:r] = np.rot90(out, -turn)
        info['levels'][name] = dict(strength=strength, changed=int(np.count_nonzero(delta)),
                                    max_delta=int(delta.max()), pixel_hash=hashlib.sha256(source).hexdigest())
        cz.save(out,name+'.png')
        cz.save(source,'portrait_'+name+'.png')
        thumbs.append(cz.preview(out,size=360))
    cz.save(np.hstack(thumbs), 'review.png')
    done('candidate')


if __name__=='__main__':
    run_skin(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
