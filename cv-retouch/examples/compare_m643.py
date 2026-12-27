"""Compare two saved candidates on the same new anatomical/detail masks."""
import argparse
from pathlib import Path
import json
from PIL import Image
import numpy as np


def compare(work, previous):
    def rows(folder):
        data = json.loads((folder/'evaluation.json').read_text('utf8'))
        if not data['ok']:
            raise ValueError('First run the independent audit')
        return data['rows']

    prior = {r['input_sha256']:r for r in rows(previous)}
    records = []
    for row in rows(work):
        if row['change'] != 'retained':
            continue
        old = prior[row['input_sha256']]
        report = row['report']
        result = work/row['round']/'result'
        with Image.open(result/'inspection.png') as strip:
            ref, _, current, _ = np.split(np.asarray(strip), 4, axis=1)
        with Image.open(previous/old['round']/'result/portrait.png') as portrait:
            crop = np.asarray(portrait.crop(tuple(report['roi_xyxy'])))[:,:,:3]
            original = np.rot90(crop,report['quarter_turn'])
        with np.load(result/'guards.npz',allow_pickle=False) as locks:
            feature = np.logical_or.reduce([locks[name] for name in ('eyes','brows','irises','nose','lips')])
            detail = np.logical_or.reduce([locks[name] for name in ('strands','lines','glints','pigment')])
            categories = dict(features=feature, details=detail, union=feature|detail)
        def count(output):
            delta = np.abs(output.astype(np.int16)-ref).max(2)
            return dict(changed=int((delta>0).sum()), **{
                name:int(np.count_nonzero(delta[mask])) for name,mask in categories.items()})
        rec = dict(source=row['source'], before=count(original), after=count(current))
        if rec['after']['union']:
            raise ValueError('Protection failed')
        records.append(rec)
    summary = {version:{k:sum(rec[version][k] for rec in records)
                        for k in ('changed','features','details','union')}
               for version in ('before','after')}
    summary.update(pairs=len(records), affected=sum(r['before']['union']>0 for r in records))
    (work/'comparison.json').write_text(json.dumps(dict(summary=summary,rows=records),indent=2),'utf8')
    print(summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    parser.add_argument('previous',type=Path)
    args = parser.parse_args()
    compare(args.job/'work',args.previous/'work')
