"""Restricted M6.5.2 worker. Composite only the exact reviewed pixel changes."""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pixel_hash(image):
    return hashlib.sha256(np.ascontiguousarray(image)).hexdigest()


def png(path):
    with Image.open(path) as im:
        require(im.format=='PNG' and im.mode in ('RGB','RGBA'),'Unexpected PNG')
        return np.asarray(im)


def composite(original, base, weights, tiles):
    """Compare each tile with the untouched base, never with an earlier tile."""
    require(original.shape==base.shape and base.shape[:2]==weights.shape and
            base.ndim==3 and base.shape[2] in (3,4) and base.dtype==original.dtype==np.uint8,
            'Invalid candidate dimensions')
    require(np.isfinite(weights).all() and weights.min()>=0 and weights.max()<=1,'Bad weights')
    out = base.copy()
    used = np.zeros(weights.shape,bool)
    peak = 0
    for info,tile in tiles:
        left,top = info['left'],info['top']
        h,w = tile.shape[:2]
        require(left>=0 and top>=0 and left+w<=base.shape[1] and top+h<=base.shape[0]
                and tile.shape[2:]==base.shape[2:] and tile.dtype==np.uint8,'Invalid tile bounds')
        area = np.s_[top:top+h,left:left+w]
        before = base[area]
        require(np.array_equal(tile[...,3:],before[...,3:]),'Alpha changed')
        diff = tile[...,:3].astype(np.int16)-before[...,:3]
        shift = diff[...,0]
        require(np.array_equal(shift,diff[...,1]) and np.array_equal(shift,diff[...,2])
                and shift.min()>=0 and shift.max()<=7,'Unexpected spot correction')
        changed = shift!=0
        require(int(changed.sum())==info['changed'] and int(shift.max())==info['lift'],
                'Wrong spot statistics')
        require(not used[area][changed].any(),'Two approved changes intersect')
        require((weights[area][changed]>.15).all(),'Protected pixel')
        if tile.shape[2]==4:
            require((tile[...,3][changed]==255).all(),'Translucent pixel')
        adjusted = tile[...,:3][changed]
        require(((adjusted>0)&(adjusted<255)).all(),'New clipping')
        excursion = adjusted.astype(np.int16)-original[area][...,:3][changed]
        require((np.abs(excursion)<=14).all(),'Total shift exceeds 14')
        # Context windows may overlap. Never write their unchanged background.
        used[area][changed] = True
        out[area][changed] = tile[changed]
        peak = max(peak,int(shift.max()))
    return out, dict(changed=int(used.sum()),max_lift=peak)


def run(source, ticket, sha):
    require(digest(ticket)==sha,'Changed selection ticket')
    plan = json.loads(ticket.read_text('utf8'))
    require(plan['mode'] in ('verify','apply') and digest(source)==plan['input_sha256'],'Wrong source or mode')
    guards = Path(plan['guards'])
    require(digest(guards)==plan['guards_sha256'],'Skin support changed')
    with np.load(guards,allow_pickle=False) as pack:
        weights = pack['weights']
    full = cz.load(source)
    x,y,r,b = plan['roi_xyxy']
    turn = plan['quarter_turn']
    require(0<=x<r<=full.shape[1] and 0<=y<b<=full.shape[0] and turn in (-1,0,1,2),
            'Wrong orientation')
    original = np.rot90(full[y:b,x:r],turn).copy()
    report = dict(mode=plan['mode'],round=plan['round'],ticket_sha256=sha,results=[])
    for item in plan['levels']:
        level = item['level']
        require(level in ('light','balanced','strong'),'Unknown strength')
        base = png(item['base'])
        full[y:b,x:r] = np.rot90(base,-turn)
        require(pixel_hash(full)==item['base_hash'],'Base differs from reviewed render')
        tiles = []
        for info in item['tiles']:
            tile = png(info['file'])
            require(pixel_hash(tile)==info['pixel_hash'],'Preview differs from audited pixels')
            tiles.append((info,tile))
        require(tiles and len({t['index'] for t,_ in tiles})==len(tiles),'Empty or duplicate selection')
        for variant,selection in enumerate((tiles,tiles[::2]) if plan['mode']=='verify' and len(tiles)>1 else (tiles,)):
            face,stats = composite(original,base,weights,selection)
            full[y:b,x:r] = np.rot90(face,-turn)
            record = dict(level=level,variant=variant,points=[t['index'] for t,_ in selection],
                          face_hash=pixel_hash(face),pixel_hash=pixel_hash(full),**stats)
            if plan['mode']=='apply' and stats['changed']:
                cz.save(face,level+'.png')
                cz.save(full,'portrait_'+level+'.png')
            report['results'].append(record)
    with Path('report.json').open('x',encoding='utf8') as f:
        json.dump(report,f,indent=2,allow_nan=False)


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
