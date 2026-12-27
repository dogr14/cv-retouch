"""Independent decoded-pixel checks for selective spot repair and replay."""
import hashlib
import importlib.util
from pathlib import Path

import numpy as np
from changzhao.run import digest

spec = importlib.util.spec_from_file_location('audit_m65', Path(__file__).with_name('audit_m65.py'))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
require,read,decode = audit.require,audit.read,audit.decode


def pixel_hash(image):
    return hashlib.sha256(np.ascontiguousarray(image)).hexdigest()


def expected_face(base,tiles):
    """Rebuild from audited horizontal runs, independently of worker diff masks."""
    out = base.copy()
    approved = np.zeros(base.shape[:2],bool)
    for info in tiles:
        tile = decode(info['file'])
        require(pixel_hash(tile)==info['pixel_hash'],'Spot preview changed')
        x,y = info['x'],info['y']
        left,top = info['left'],info['top']
        changed = 0
        for dx,dy,width in info['runs']:
            a,b = x+dx,y+dy
            u,v = a-left,b-top
            require(0<=a<a+width<=base.shape[1] and 0<=b<base.shape[0]
                    and 0<=u<u+width<=tile.shape[1] and 0<=v<tile.shape[0]
                    and not approved[b,a:a+width].any(),'Invalid or overlapping approved run')
            out[b,a:a+width] = tile[v,u:u+width]
            approved[b,a:a+width] = True
            changed += width
        require(changed==info['changed'],'Incorrect run length')
    extra = audit.validate_delta(base,out,approved)
    require(np.array_equal(extra>0,approved) and extra.max()<=7,'Different approved coverage')
    return out,int(approved.sum()),int(extra.max())


def verify(folder,ticket,worker_sha,sha):
    record = read(folder/'round.json')
    plan = read(ticket)
    require(record['args']==[str(ticket),sha] and digest(ticket)==sha and
            record['script_sha256']==worker_sha==digest(folder/'task.py')
            and record['input_sha256']==plan['input_sha256']==digest(Path(record['source'])),
            'Unexpected execution evidence')
    root = folder/'result'
    report = read(root/'report.json')
    x,y,r,b = plan['roi_xyxy']
    turn = plan['quarter_turn']
    original = decode(Path(plan['original']))
    require(digest(Path(plan['guards']))==plan['guards_sha256'],'Changed protection')
    with np.load(plan['guards'],allow_pickle=False) as guards:
        w = guards['weights']
    outputs = set()
    measured = []
    for item in plan['levels']:
        level = item['level']
        portrait = decode(Path(item['native'])).copy()
        require(pixel_hash(portrait)==item['base_hash'],'Base image does not match its audit')
        upright = np.rot90(portrait[y:b,x:r],turn)
        base = upright.copy()
        require(np.array_equal(base,decode(Path(item['base']))),'Original base crop changed')
        all_tiles = item['tiles']
        variants = [all_tiles]
        if plan['mode']=='verify' and len(all_tiles)>1:
            variants.append([t for i,t in enumerate(all_tiles) if i%2==0])
        for variant,tiles in enumerate(variants):
            face,changed,peak = expected_face(base,tiles)
            audit.validate_delta(original,face,w>0)
            upright[:] = face
            face_hash,full_hash = pixel_hash(face),pixel_hash(portrait)
            if plan['mode']=='apply' and changed:
                full_name = 'portrait_'+level+'.png'
                face_name = level+'.png'
                outputs.update((full_name,face_name))
                require(np.array_equal(decode(root/face_name),face),'Saved crop changed')
                require(np.array_equal(decode(root/full_name),portrait),'Saved portrait changed')
            measured.append(dict(level=level,variant=variant,points=[t['index'] for t in tiles],
                                 face_hash=face_hash,pixel_hash=full_hash,changed=changed,max_lift=peak))
        del upright,portrait
    require({f.name for f in root.iterdir()}==outputs|{'report.json'},'Unexpected output files')
    require(report==dict(mode=plan['mode'],round=plan['round'],ticket_sha256=sha,results=measured),
            'Rendered pixels differ from selected trial')
    return measured
