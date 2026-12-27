"""End-to-end Windows test using only generated color patches and fixture labels."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest,execute

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT/'examples/select_m652.py'
spec = importlib.util.spec_from_file_location('select_m652',SCRIPT)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def inputs(work,index,turn):
    # Non-square upright crop with real alpha outside the protected support.
    rgb = np.full((128,168,4),(190,154,134,255),np.uint8)
    rgb[:6,:,3] = 90
    y,x = np.ogrid[:128,:168]
    for pos,depth in [(54,12),(80,10),(106,8)]:
        rgb[(x-pos)**2+(y-72)**2<=9,:3] -= depth
    weights = np.zeros(rgb.shape[:2],'f')
    weights[12:-12,12:-12] = .8
    points = np.zeros((68,2),'f')
    points[36:42],points[42:48],points[8] = (28,35),(138,35),(83,118)
    native = np.rot90(rgb,-turn)
    h,w = native.shape[:2]
    src = np.full((h+21,w+27,4),(39,56,61,255),np.uint8)
    src[8:8+h,11:11+w] = native
    source = work/f'fixture-{index}.png'
    cz.save(src,source)
    folder = work/'protection'/f'{index:03d}'
    folder.mkdir(parents=True)
    locks = {key:np.zeros_like(weights,dtype=bool) for key in app.prior.audit.LOCKS}
    locks['non_skin'] = weights==0
    np.savez(folder/'guards.npz',weights=weights,points68=points,**locks)
    allowed = np.zeros(src.shape[:2],'uint8')
    allowed[8:8+h,11:11+w] = np.rot90((weights>0).astype('uint8')*255,-turn)
    Image.fromarray(allowed).save(folder/'allowed.png')
    cz.save(src,folder/'subjects.png')
    report = dict(chosen=1,state='candidate',selection=dict(reason='synthetic_fixture'),
                  mesh=dict(reason='verified'),pose=dict(eye_px=110),quarter_turn=turn,
                  roi_xyxy=[11,8,11+w,8+h],preview_wh=[w+27,h+21],subjects=[dict(id=1)],
                  masks={k:int(a.sum()) for k,a in locks.items()})
    app.write(folder/'report.json',report)
    ticket = folder/'evidence.json'
    record = dict(input_sha256=digest(source),subject=1,group='single',state='candidate')
    app.write(ticket,dict(record,files={f.name:digest(f) for f in folder.iterdir()}))
    return dict(record,source=str(source),evidence=str(ticket),sha256=digest(ticket))


def build():
    fixture = cz.project.create('M652-synthetic-fixture')
    work = fixture/'work'
    samples = [inputs(work,i,turn) for i,turn in enumerate((0,1,-1,2),1)]
    batch = app.module('batch_m651')
    script = work/'skin.py'
    script.write_text(app.module('batch_m65').assemble(),'utf8')
    app.write(work/'cohort.json',dict(script_sha256=digest(script),samples=samples))
    for i,item in enumerate(samples+[samples[0]],1):
        execute(fixture,'skin'+str(i) if i<=len(samples) else 'repeat',script,
                item['source'],[item['evidence'],item['sha256']])
    app.prior.audit.audit(fixture)
    skin = batch.run(fixture)
    app.prior.audit.audit(skin)
    app.module('compare_m651').compare(skin)
    review = app.prior.build(skin)
    ctx = app.context(review)
    labels = []
    for row,_ in ctx['records'].values():
        pts = row['report']['spots']['points']
        assert len(pts)==3 and not any(p['applied'] for p in pts)
        labels.append(dict(**app.feedback.identity(row),spots=['soften','keep','soften'],
                           decision=None,preference=None,note='Synthetic test only',
                           rating=dict.fromkeys(app.LEVELS)))
    payload = dict(version='M6.5.1',labels=labels)
    payload['selection'] = dict(version='M6.5.2',audit_sha256=ctx['audit_sha256'],items=app.selection(ctx,payload))
    export = work/'fixture-selection.json'
    app.write(export,payload)
    cmd = [sys.executable,'-I','-B','-X','utf8',str(SCRIPT),str(review),'--labels',str(export)]
    output = subprocess.check_output(cmd,encoding='utf8')
    result = Path(output.strip().splitlines()[-1])
    report = json.loads((result.parent/'evaluation.json').read_text('utf8'))
    assert report['ok'] and report['summary']['portraits']==12 and report['replay']=='001-skin1'
    assert result.is_file() and not list((result.parent.parent/'final').iterdir())
    for row in report['rows']:
        entry = app.read(result.parent/row['ticket'])
        for detail in entry['levels']:
            old = app.audit.decode(Path(detail['native']))
            new = app.audit.decode(result.parent/row['folder']/'result'/('portrait_'+detail['level']+'.png'))
            a,b,c,d = entry['roi_xyxy']
            # Locate the three disks independently from the upright crop.
            change = np.rot90((old!=new).any(axis=2)[b:d,a:c],entry['quarter_turn'])
            assert np.array_equal(old[...,3],new[...,3])
            assert change[72,54] and change[72,106] and not change[:,69:91].any()
            assert int(change.sum())==int((old!=new).any(axis=2).sum())
    print('Synthetic RGBA, four orientations, two approved spots, one kept, all levels and replay passed')
    print(result)


if __name__=='__main__':
    build()
