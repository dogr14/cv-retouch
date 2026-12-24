"""Read-only, pinned 478-point comparison and visible jaw profiles."""
import argparse
from pathlib import Path
import time

from PIL import Image
import numpy as np
import cv2

import benchmark_face as bench
from project_paths import CONFIG, MODELS
from retouch_core import check
import face_guard
from jaw_mesh import mesh, OVAL, VERSION


SECOND="0152c3696569c8050c17160b0f91b2104182ac878b529d9087b33baa21772feb"


def profiles(frame,name):
    if name=="DSC_2692":
        x=np.arange(278,350,3)
        line=np.c_[x,.7*x+592]+[2971,1972]
        normal=np.array([.7,-1])/np.hypot(.7,1)
        offset=np.array(bench.edge_measure(frame,frame)["old"])
    else:
        x=np.arange(340,460,5)
        line=np.c_[x,667-x]+[2350,2900]
        normal=np.array([-1,-1])/np.sqrt(2)
        ray=np.arange(-40,41,.25)
        samples=(line[:,None,:]+normal*ray[:,None]).astype(np.float32)
        values=cv2.cvtColor(cv2.remap(frame,samples[...,0],samples[...,1],cv2.INTER_LINEAR),
                            cv2.COLOR_RGBA2GRAY).astype(np.float32)
        slope=np.gradient(cv2.GaussianBlur(values,(161,1),24),axis=1)
        offset=ray[np.argmax(np.abs(slope),axis=1)]
    return line+offset[:,None]*normal,offset


def distances(samples,line):
    segments=np.diff(line,axis=0)
    delta=samples[:,None]-line[:-1]
    t=(delta*segments).sum(2)/np.maximum(1e-9,(segments**2).sum(1))
    return np.linalg.norm(delta-np.clip(t,0,1)[...,None]*segments,axis=2).min(axis=1)


def compare_steps(name,folder,frame,rec,labels,skin,path):
    grid=bench.contact_selection(labels.shape)
    step=bench.contact_step()
    if name=="DSC_2718":
        grid.fill(0)
        poly=np.array([[270,305],[470,130],[544,175],[493,306],[346,401],[275,386]])+[2350,2900]
        cv2.fillPoly(grid,[np.rint(poly/[5504,8256]*1024).astype(np.int32)],255)
        step["adjust"]=dict(jaw_width=-2,right=0)
    Image.fromarray(grid).save(folder/"selection.png")
    grid=face_guard.face_grid(labels,grid,True)
    extent=np.array(frame.shape[1::-1])
    features=bench.features(np.array(rec["landmarks"])*(extent-1),extent)
    _,anchor=profiles(frame,name)
    rows=[]
    for version in (bench.face_slim.VERSION,VERSION):
        recipe=dict(step,version=version)
        ctx=face_guard.for_step(path,rec,bench.INPUTS/(name+".png"),recipe)
        after=frame.copy()
        stats={}
        row=dict(recipe=recipe,review="待确认")
        tag="v"+version[-1]
        start=time.perf_counter()
        try:
            bench.pp.validate(dict(pipeline="portrait/1",scope=dict(selection=bench.digest(grid)),steps=[recipe]))
            bench.pp.apply_step(after,grid,skin,ctx["points"],recipe,face_ctx=ctx,geometry=stats)
        except ValueError as exc:
            row.update(error=str(exc),unchanged=np.array_equal(frame,after))
        row["seconds"]=round(time.perf_counter()-start,4)
        rows.append(row)
        if "error" in row:
            continue
        row.update(bench.audit(frame,after,labels,features,grid),geometry=stats)
        _,new=profiles(after,name)
        shifts=new-anchor
        limit=stats["max_motion_px"]+.25
        row.update(profile_shift_px=shifts.tolist(),median_shift_px=float(np.median(shifts)),
                   unreliable_indices=np.flatnonzero(np.abs(shifts)>limit).tolist(),
                   inward=int((shifts>0).sum()),outward=int((shifts<0).sum()))
        box=[3170,2672,3400,2888] if name=="DSC_2692" else [2350,2900,3030,3480]
        bench.evidence(folder,tag,frame,after,box)
        bundle=folder/(tag+"-replay")
        bench.face_replay.freeze(bundle,frame,after,grid,ctx,recipe,stats)
        row["exact_replay"]=np.array_equal(bench.face_replay.replay(bundle,frame),after)
        tiled=frame.copy()
        bench.face_slim.render(tiled,grid,ctx,recipe,tile=127)
        row["tile_equal"]=np.array_equal(tiled,after)
        del tiled
    return rows


def compare(name,folder,weights):
    src=bench.INPUTS/(name+".png")
    meta=bench.m14.metadata(src)[0]
    path=bench.PROCESSED/"review-local"/"refined"/"m1.7.1"/meta["sha256"][:24]/"detail"/"recipe.json"
    rec,(labels,skin)=bench.m14.frozen(path,meta,bench.m14.VERSION)
    frame=bench.m14.load(src,False)
    p=np.array(rec["landmarks"])*(np.array(frame.shape[1::-1])-1)
    row=dict(photo=name,source=meta,mode=rec["mode"],runs=[],review="待确认")
    with bench.Memory() as mem:
        for _ in range(4):
            start=time.perf_counter()
            xy,score,info=mesh(frame,p,weights)
            row["runs"].append(dict(info,elapsed_ms=round((time.perf_counter()-start)*1000,3)))
    row.update(mem.result(),presence_logit=score)
    bench.save(folder/"mesh.json",dict(points=xy.tolist(),oval=OVAL,pose=p.tolist()))
    left,top=np.maximum(0,np.floor(p.min(0)-95).astype(int))
    right,bottom=np.ceil(p.max(0)+95).astype(int)
    crop=frame[top:bottom,left:right,:3].copy()
    for line,color in ((p[:17],(255,160,0)),(xy[OVAL],(0,235,255))):
        cv2.polylines(crop,[np.rint(line-[left,top]).astype(np.int32)],False,color,4)
    if rec["mode"]!="detail":
        row["refused"]="侧脸或遮挡，禁止变形"
    else:
        check(meta["sha256"]=={"DSC_2692":bench.CONTACT_SOURCE,"DSC_2718":SECOND}[name],"fixture mismatch")
        samples,offset=profiles(frame,name)
        for point in samples:
            cv2.circle(crop,tuple(np.rint(point-[left,top]).astype(int)),3,(0,255,60),-1)
        row["profile_xy"]=samples.tolist()
        row["steps"]=compare_steps(name,folder,frame,rec,labels,skin,path)
        for tag,line in (("pose",p[:17]),("mesh",xy[OVAL])):
            d=distances(samples,line)
            row[tag]=dict(median_px=float(np.median(d)),max_px=float(d.max()))
    im=Image.fromarray(crop)
    im.thumbnail((850,850))
    im.save(folder/"contours.png")
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out
    cfg=face_guard.read(CONFIG/"face_mesh_478.json")
    weights=(MODELS/cfg["local_file"]).read_bytes()
    check(bench.digest(weights)==cfg["sha256"],"mesh checksum mismatch")
    out.mkdir(parents=True)
    rows=[]
    for name in bench.SAMPLES:
        folder=out/name
        folder.mkdir()
        row=compare(name,folder,weights)
        rows.append(row)
        bench.save(folder/"checks.json",row)
        print(name,row.get("pose"),row.get("mesh"),row["presence_logit"],flush=True)
    bench.save(out/"summary.json",dict(model=cfg,results=rows))


if __name__=="__main__":
    main()
