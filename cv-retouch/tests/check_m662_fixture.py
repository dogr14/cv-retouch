"""Windows integration check. Generated color patches only, no human selections."""
import importlib.util
from pathlib import Path

import numpy as np
from PIL import Image
import changzhao as cz
from changzhao.run import digest, execute


spec = importlib.util.spec_from_file_location(
    'audit_m662', Path(__file__).resolve().parents[1]/'examples/audit_m662.py')
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)
batch = verify.batch
write = batch.write


def sample(work, index, turn):
    y, x = np.ogrid[:128, :168]
    clean = np.full((128, 168, 3), [185, 152, 131], np.uint8)
    clean += (x//6)[..., None].astype('uint8')
    field = clean.astype('f')
    for cx, color in [(40, (9, -4, 0)), (84, (-10, -10, -10)), (128, (-3, -9, -12))]:
        field += np.exp(-((x-cx)**2+(y-72)**2)/10)[..., None]*color
    rgb = np.dstack((np.rint(field).astype('uint8'), np.full((128, 168), 255, np.uint8)))
    rgb[:6, :, 3] = 90
    weights = np.zeros(rgb.shape[:2], 'f')
    weights[12:-12, 12:-12] = .8
    face = np.rot90(rgb, -turn)
    h, w = face.shape[:2]
    full = np.full((h+21, w+27, 4), [39, 56, 61, 255], np.uint8)
    full[8:h+8, 11:w+11] = face
    path = work/f'fixture-{index}.png'
    cz.save(full, path)
    folder = work/'protection'/f'{index:03d}'
    folder.mkdir(parents=True)
    locks = {key: np.zeros_like(weights, bool) for key in batch.helpers.audit.LOCKS}
    locks['non_skin'] = weights == 0
    points = np.zeros((68, 2), 'f')
    points[36:42], points[42:48], points[8] = (28, 35), (138, 35), (83, 118)
    np.savez(folder/'guards.npz', weights=weights, points68=points, **locks)
    allowed = np.zeros(full.shape[:2], 'uint8')
    allowed[8:h+8, 11:w+11] = np.rot90((weights > 0).astype('uint8')*255, -turn)
    Image.fromarray(allowed).save(folder/'allowed.png')
    cz.save(full, folder/'subjects.png')
    report = dict(chosen=1, state='candidate', selection=dict(reason='synthetic_fixture'),
                  mesh=dict(reason='verified'), pose=dict(eye_px=110), quarter_turn=turn,
                  roi_xyxy=[11, 8, w+11, h+8], preview_wh=[w+27, h+21], subjects=[dict(id=1)],
                  masks={k: int(a.sum()) for k, a in locks.items()})
    write(folder/'report.json', report)
    ticket = folder/'evidence.json'
    record = dict(input_sha256=digest(path), subject=1, group='single', state='candidate')
    write(ticket, dict(record, files={f.name: digest(f) for f in folder.iterdir()}))
    return dict(record, source=str(path), evidence=str(ticket), sha256=digest(ticket))


def build():
    fixture = cz.project.create('M662-synthetic-fixture')
    work = fixture/'work'
    items = [sample(work, i, turn) for i, turn in enumerate((0, 1, -1, 2), 1)]
    m661 = batch.module('batch_m661')
    m66 = m661.m66
    script = work/'skin.py'
    script.write_text(m66.skin.assemble(), 'utf8')
    write(work/'cohort.json', dict(script_sha256=digest(script), samples=items))
    for i, item in enumerate(items+[items[0]], 1):
        execute(fixture, 'skin'+str(i) if i <= len(items) else 'repeat', script,
                item['source'], [item['evidence'], item['sha256']])
    m66.audit.audit(fixture)
    first = m66.baseline.run(fixture)
    m66.audit.audit(first)
    source = m661.run(m66.run(first))
    batch.module('compare_m661').compare(source)
    review = batch.scan(source)
    summary = verify.audit(review)
    assert summary['new'] == 4 and summary['color'] == 8 and summary['tiles'] == 36
    return source, review


def check_selection(source, review):
    rows = verify.read(review/'work/preview-audit.json')['rows']
    for name, entries in rows.items():
        expected = [p['point']['kind'] for p in entries]
        assert expected == ['warm_shadow', 'prior_review', 'redness']
        result = source/'work'/name/'result'
        ref = verify.read(result/'report.json')
        x, y, r, b = ref['roi_xyxy']
        turn = ref['quarter_turn']
        old = verify.decode(result/'portrait_balanced.png')
        for level in verify.levels:
            new = verify.decode(verify.apply(review, name, [1, 3], level))
            delta = new[..., :3].astype('i2')-old[..., :3]
            change = np.any(delta != 0, axis=2)
            upright = np.rot90(change[y:b, x:r], turn)
            assert upright[72, 40] and upright[72, 128] and not upright[:, 68:99].any()
            assert upright.sum() == change.sum() and np.array_equal(new[..., 3], old[..., 3])
            assert np.max(np.ptp(delta, axis=2)) > 0
    print('PASS: 4 orientations, 12 selected trials, 1 unselected mark per trial.')
    print(review)


if __name__ == '__main__':
    check_selection(*build())
