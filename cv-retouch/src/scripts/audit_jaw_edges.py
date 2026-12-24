"""Measure a fixed luminance crossing on the existing full-resolution comparison crops."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from benchmark_shadow import FIXED
from retouch_core import check


def profile(frame,points,normal):
    # Average five parallel probes rather than fitting an editing displacement field.
    tangent=np.array([-normal[1],normal[0]])
    path=(points[:,None,None]+np.arange(-2,3)[:,None,None]*tangent+
          np.arange(-20,21)[:,None]*normal)
    check(((path>=0)&(path<np.array(frame.shape[1::-1])-1)).all(),"reference probe outside crop")
    gray=cv2.cvtColor(frame,cv2.COLOR_RGB2GRAY).astype(np.float32)
    sample=cv2.remap(gray,path.reshape(-1,41,2).astype(np.float32),None,cv2.INTER_LINEAR)
    return cv2.GaussianBlur(sample.reshape(len(points),5,41).mean(axis=1),(7,1),1.5)


def measure(before,after,line):
    x,y=np.asarray(line).T
    xs=np.linspace(x[0],x[-1],33)
    points=np.column_stack([xs,np.interp(xs,x,y)])
    normal=np.array([y[-1]-y[0],x[0]-x[-1]],float)
    normal/=np.linalg.norm(normal)
    a=profile(before,points,normal)
    b=profile(after,points,normal)
    def crossing(values,threshold):
        indices=np.flatnonzero((values[:-1]<threshold)&(values[1:]>=threshold))
        if len(indices)!=1:
            return None
        i=int(indices[0])
        if i<3 or i>=len(values)-4 or values[i+1]-values[i]<.7:
            return None
        return i+float((threshold-values[i])/(values[i+1]-values[i]))
    shifts=[]
    for orig,candidate in zip(a,b):
        lo,hi=orig[:4].mean(),orig[-4:].mean()
        threshold=(lo+hi)/2
        start,stop=(crossing(row,threshold) for row in (orig,candidate))
        if hi-lo<16 or start is None or stop is None or abs(stop-start)>10:
            shifts.append(None)
        else:
            shifts.append(round(stop-start,3))
    valid=[v for v in shifts if v is not None]
    return dict(edge_px=shifts,measured=len(valid),inward_half=sum(v>=.5 for v in valid),
                outward_half=sum(v<=-.5 for v in valid),median=float(np.median(valid)) if valid else None)


def audit(root):
    rows=[]
    live=(root/"result.json").exists()
    if live:
        data=json.loads((root/"result.json").read_text(encoding="utf8"))
        checks=[(v["id"],mode,v) for mode,v in data.items()]
    else:
        data=json.loads((root/"summary.json").read_text(encoding="utf8"))
        checks=[(row["photo"],row.get("source"),row) for row in data]
    for name,mode,row in checks:
        if row["state"]!="review" or "reference" not in row:
            continue
        if live:
            name=next(n for n,v in FIXED.items() if v[0][:24]==name)
        _,(l,t,r,b),line,polys=FIXED[name]
        sub=root/(mode if live else name+"-"+mode)
        with Image.open(sub/"comparison.png") as im:
            check(im.size==(3*(r-l),b-t),"expected unscaled comparison")
            before,after,diff=np.hsplit(np.asarray(im),3)
        check(np.array_equal(diff,cv2.convertScaleAbs(cv2.absdiff(before,after),alpha=5)),
              "comparison delta mismatch")
        changed=np.any(before!=after,axis=2)
        for key,poly in polys.items():
            mask=cv2.fillPoly(np.zeros(changed.shape,np.uint8),[np.int32(poly)],1)
            check(not (changed & (mask>0)).any(),key+" changed")
        report=measure(before,after,line)
        rows.append(dict(photo=name,source=mode,**report))
        print(root.name,name,mode,report["measured"],report["inward_half"],report["outward_half"])
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("roots",nargs="+",type=Path)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    results={root.name:audit(root) for root in args.roots}
    with args.out.open("x",encoding="utf8") as file:
        json.dump(results,file,ensure_ascii=False,indent=2)
