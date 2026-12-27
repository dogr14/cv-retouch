"""Low-integrity worker for isolated, optional spot previews on audited crops."""
import json
from pathlib import Path
import sys

import cv2 as cv
import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


def preview(original, base, weight, x, y, radius, strength):
    """Soften one compact shadow, keeping the surrounding light gradient."""
    h,w = weight.shape
    r = radius
    if (type(r) is not int or r<2 or min(x,y,w-x-1,h-y-1)<2*r
            or original.shape!=base.shape or base.shape[:2]!=(h,w)
            or base.ndim!=3 or base.shape[2] not in (3,4)
            or original.dtype!=np.uint8 or base.dtype!=np.uint8
            or not np.isfinite(weight).all() or weight.min()<0 or weight.max()>1
            or not 0<strength<=1):
        raise ValueError('Invalid spot window')
    window = np.s_[y-2*r:y+2*r+1,x-2*r:x+2*r+1]
    crop = base[window]
    skin = weight[window]
    if np.any(skin<=.15) or (crop.shape[2]==4 and np.any(crop[...,3]!=255)):
        raise ValueError('Spot window intersects protected or transparent pixels')
    dy,dx = np.mgrid[-2*r:2*r+1,-2*r:2*r+1].astype('f')/r
    dist = np.hypot(dx,dy)
    ring = (dist>=1.45)&(dist<=2)
    # Fit a plane to the local ring. Opposite samples estimate directional
    # lighting while excluding the center. Dampen the residual near the edge.
    luminance = cv.cvtColor(crop[...,:3].astype('f'),cv.COLOR_RGB2GRAY)
    ref = np.median(luminance[ring])
    residual = np.clip(luminance[ring]-ref,-12,12)
    def slope(axis):
        q = axis[ring]
        return np.dot(q,residual)/np.dot(q,q)
    difference = ref + dx*slope(dx) + dy*slope(dy) - luminance
    depth = cv.GaussianBlur(difference,(0,0),max(.6,.28*r))
    falloff = np.maximum(0, 1-(dist/1.45)**2)**1.5
    target = np.clip(depth*.68,0,7)*skin*falloff*strength
    # Do not lift above the estimated surround or widen any channel's
    # total excursion beyond 14 relative to the original source.
    rgb = crop[...,:3].astype(np.int16)
    delta = rgb-original[window][...,:3]
    limit = np.minimum(254-rgb.max(2),14-delta.max(2))
    shift = np.maximum(0,np.minimum(np.rint(target),np.minimum(limit,np.floor(difference))))
    result = base.copy()
    result[window][...,:3] = rgb+shift.astype(np.int16)[...,None]
    return result


def run(source, path, checksum):
    cv.setNumThreads(1)
    if digest(path)!=checksum:
        raise ValueError('Changed ticket')
    ticket = json.loads(path.read_text('utf8'))
    if digest(source)!=ticket['input_sha256']:
        raise ValueError('Wrong portrait')
    paths = {}
    for name,record in ticket['files'].items():
        file = Path(record['path'])
        if digest(file)!=record['sha256']:
            raise ValueError('Changed proof '+name)
        paths[name] = file
    report = json.loads(paths['report'].read_text('utf8'))
    with np.load(paths['guards'],allow_pickle=False) as guards:
        weight = guards['weights']
    u,v,_,_ = report['patch_xyxy']
    trials = []
    for index,p in enumerate(report['spots']['points']):
        if p['applied']:
            continue
        x,y,r = p['x']+u,p['y']+v,p['radius']
        margin = max(72,2*r+1)
        h,w = weight.shape
        box = (max(0,x-margin),max(0,y-margin),min(w,x+margin+1),min(h,y+margin+1))
        a,b,c,d = box
        def tile(name):
            with Image.open(paths[name]) as image:
                if image.size!=(w,h) or image.mode not in ('RGB','RGBA'):
                    raise ValueError('Unexpected proof size or mode')
                return np.asarray(image.crop(box))
        original = tile('original')
        point = dict(index=index, box=list(box), levels={})
        for level,factor in (('light',.42),('balanced',.73),('strong',1.)):
            base = tile(level)
            trial = preview(original,base,weight[b:d,a:c],x-a,y-b,r,factor)
            delta = trial[...,0].astype(np.int16)-base[...,0]
            name = f'point-{index+1}-{level}.png'
            cz.save(trial,name)
            point['levels'][level] = dict(file=name,changed=int(np.count_nonzero(delta)),
                                           lift=int(delta.max()))
        trials.append(point)
    with Path('previews.json').open('x',encoding='utf8') as f:
        json.dump(trials,f,indent=2,allow_nan=False)


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
