"""Controlled native-resolution portrait warp comparisons. Never writes project state."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time

from PIL import Image, ImageDraw
import numpy as np
import cv2

from project_paths import PROCESSED, INPUTS
import portrait_pipeline as pp
import face_guard
import face_replay
import face_slim
import style_m14 as m14
from region_grade import LABELS, grid_indices
from parts_gpu import POSE, POSE_SHA
from segment_gpu import MODEL, SHA

SAMPLES=("DSC_2692","DSC_2709","DSC_2718")
CONTACT_SOURCE="9cd192500d134318511f62db18b52d46c49c0473ef9e60b37373da2a5e67ab05"


def save(path,obj):
    with path.open("x",encoding="utf8") as stream:
        json.dump(obj,stream,ensure_ascii=False,indent=2,allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Memory:
    """Board-wide usage, including other applications. No process attribution."""
    def __enter__(self):
        self.samples=[]
        self.proc=None
        try:
            self.proc=subprocess.Popen(["nvidia-smi","--id=0","--query-gpu=memory.used",
                                        "--format=csv,noheader,nounits","-lms","100"],
                                       stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
                                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError:
            return self
        self.thread=threading.Thread(target=self.read,daemon=True)
        self.thread.start()
        for _ in range(50):
            if self.samples or self.proc.poll() is not None:
                break
            time.sleep(.02)
        return self

    def read(self):
        for line in self.proc.stdout:
            if line.strip().isdigit():
                self.samples.append(int(line.strip()))

    def __exit__(self,*args):
        if self.proc:
            self.proc.terminate()
            self.proc.wait()
            self.thread.join()
            self.proc.stdout.close()

    def result(self):
        return dict(board_mib_start=self.samples[0] if self.samples else None,
                    board_mib_peak=max(self.samples,default=None),samples=len(self.samples))


def features(pts,size):
    area=np.zeros((1024,1024),np.uint8)
    p=np.rint(pts/size*1024).astype(np.int32)
    for a,b in ((17,22),(22,27),(27,36),(36,42),(42,48),(48,68)):
        cv2.fillConvexPoly(area,cv2.convexHull(p[a:b]),255)
    rx,ry=np.maximum(1,np.ceil(.04*np.linalg.norm(pts[16]-pts[0])*1024/size)).astype(int)
    return cv2.dilate(area,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*rx+1,2*ry+1)))


def audit(before,after,labels,feature,grid):
    counts=dict.fromkeys(LABELS,0)
    h,w=before.shape[:2]
    total=alpha=outside=clipped=fixed=partial=0
    for y in range(0,h,256):
        a,b=before[y:y+256],after[y:y+256]
        ix=np.ix_(grid_indices(h,y,y+len(a)),grid_indices(w))
        changed=np.any(a!=b,axis=2)
        total+=int(changed.sum())
        if a.shape[2]==4:
            alpha+=int((a[...,3]!=b[...,3]).sum())
            partial+=int(np.count_nonzero(changed & (a[...,3]<255)))
        if not changed.any():
            continue
        old,new=a[changed,:3],b[changed,:3]
        clipped+=int(np.any(((old!=new)&((new==255)|(new==0))),axis=1).sum())
        fixed+=int(np.count_nonzero(changed & (feature[ix]>0)))
        outside+=int(np.count_nonzero(changed & (grid[ix]==0)))
        for name,n in zip(LABELS,np.bincount(labels[ix][changed],minlength=len(LABELS))):
            counts[name]+=int(n)
    return dict(changed=total,features_changed=fixed,changed_by_label=counts,alpha_changed=alpha,
                nonopaque_changed=partial,outside_changed=outside,new_clipped=clipped,pixel_sha256=digest(after))


def evidence(folder,stem,before,after,box):
    l,t,r,b=box
    a,z=before[t:b,l:r,:3],after[t:b,l:r,:3]
    diff=cv2.absdiff(a,z)
    pair=np.hstack([a,z,cv2.convertScaleAbs(diff,alpha=5)])
    image=Image.fromarray(pair)
    image.thumbnail((2100,1050),Image.Resampling.LANCZOS)
    image.save(folder/(stem+".png"))


def old_steps(points,extent):
    axis=points[16]-points[0]
    moves=[]
    for i,sign in ((5,1),(11,-1)):
        start=points[i]+sign*.075*axis
        moves.append(dict(start=(start/extent).tolist(),end=((start+sign*.01*axis)/extent).tolist(),
                          radius=float(.18*np.linalg.norm(axis)/min(extent+1))))
    return [dict(op="liquify",moves=moves),dict(op="reshape",width=-2)]


def edge_measure(before,after):
    # DSC_2692 only. Search across the visible jaw shadow, independently of warp anchors.
    x=np.arange(278,350,3)
    line=np.c_[x,.7*x+592]+[2971,1972]
    n=np.array([.7,-1])/np.hypot(.7,1)
    ray=np.arange(-28,29,.25)
    samples=(line[:,None,:]+n*ray[:,None]).astype(np.float32)
    def strongest(image):
        data=cv2.remap(image,samples[...,0],samples[...,1],cv2.INTER_LINEAR)
        values=cv2.cvtColor(data,cv2.COLOR_RGBA2GRAY).astype(np.float32)
        slope=cv2.GaussianBlur(values,(81,1),12)
        return ray[np.argmax(np.gradient(slope,axis=1),axis=1)]
    old,new=strongest(before),strongest(after)
    return dict(old=old.tolist(),new=new.tolist(),median_inward_px=float(np.median(new-old)))


def contact_selection(shape):
    # Hand-traced test fixture, valid only for this exact original.
    polygon=np.array([[233,790],[288,763],[305,719],[402,755],[399,859],[305,888],[233,877]])+[2971,1972]
    grid=np.zeros(shape,np.uint8)
    cv2.fillPoly(grid,[np.rint(polygon/[5504,8256]*1024).astype(np.int32)],255)
    return grid


def contact_step():
    return dict(op="face_slim",version=face_slim.VERSION,boundary="selected_jaw",
                adjust=dict(jaw_width=-2,left=0))


def probes(folder,before,grid,ctx):
    """Small native checks of signed controls, pen replay and deliberate refusals."""
    rows=[]
    try:
        view=face_guard.perceive(before,grid,ctx)
    except ValueError as exc:
        return [dict(photo=folder.name,error=str(exc),review="待确认")]
    extent=np.array(before.shape[1::-1])-1
    start=face_slim.locate(view,5)+view["box"][:2]
    end=start+view["axis"]*.01*view["span"]
    push=dict(kind="push",path=[(start/extent).tolist(),(end/extent).tolist()],radius=15,strength=75,feather=75)
    freeze=dict(push,kind="freeze",path=[(end/extent).tolist()],radius=5,strength=100)
    trials=[(k,dict(adjust={k:v})) for k,v in (("face_width",-2),("jaw_width",-2),
            ("cheekbone_height",1),("chin_length",-1))]
    trials.extend([("left",dict(adjust=dict(jaw_width=-2,right=0))),
                   ("right",dict(adjust=dict(jaw_width=-2,left=0))),
                   ("push",dict(strokes=[push])),("protected",dict(strokes=[push,freeze])),
                   ("overreach",dict(strokes=[dict(push,radius=4,strength=100)]))])
    for name,options in trials:
        step=dict(op="face_slim",version=face_slim.VERSION,**options)
        result=before.copy()
        entry=dict(photo=folder.name,trial=name,step=step,review="待确认")
        start_time=time.perf_counter()
        try:
            entry["geometry"]=face_slim.render(result,grid,ctx,step)
            entry["seconds"]=round(time.perf_counter()-start_time,4)
            tiled=before.copy()
            face_slim.render(tiled,grid,ctx,step,tile=157)
            entry["tile_equal"]=np.array_equal(tiled,result)
            entry["sha256"]=digest(result)
            x,y=np.rint(end).astype(int)
            entry["pen_center_changed"]=bool((before[y,x]!=result[y,x]).any())
            evidence(folder,name,before,result,view["box"])
        except ValueError as exc:
            entry.update(error=str(exc),atomic=np.array_equal(before,result))
        rows.append(entry)
    save(folder/"probes.json",rows)
    return rows


def sample(name,folder,stage):
    folder.mkdir()
    src=INPUTS/(name+".png")
    meta=m14.metadata(src)[0]
    root=PROCESSED/"review-local"/"refined"/"m1.7.1"/meta["sha256"][:24]
    path=root/"detail"/"recipe.json"
    rec,(labels,skin)=m14.frozen(path,meta,m14.VERSION)
    info=m14.read(root/"base"/"report.json")["inference"]
    before=m14.load(src,False)
    extent=np.array(before.shape[1::-1])-1
    pts=np.array(rec["landmarks"])*extent
    span=np.linalg.norm(pts[16]-pts[0])
    box=[*np.maximum(0,pts.min(axis=0)-.14*span).astype(int).tolist(),
         *np.minimum(extent,pts.max(axis=0)+.14*span).astype(int).tolist()]
    grid=np.where(labels==LABELS.index("face_skin"),255,0).astype(np.uint8)
    feature=features(pts,extent+1)
    for tag,mask in (("labels",labels),("skin",skin),("features",feature),("scope",grid)):
        Image.fromarray(mask).save(folder/(tag+".png"))
    save(folder/"perception.json",dict(source=meta,mode=rec["mode"],landmarks=rec["landmarks"],
         maps=rec["maps"],inference=info,box=box,input_pixels=digest(before)))
    lines=before[box[1]:box[3],box[0]:box[2],:3].copy()
    gray=cv2.cvtColor(lines,cv2.COLOR_RGB2GRAY)
    mean_y=round(float(gray.mean()),2)
    for i,p in enumerate(pts):
        cv2.circle(lines,tuple(np.rint(p-box[:2]).astype(int)),max(3,round(span*.005)),
                   (0,255,220) if i<17 else (255,190,20),-1)
    Image.fromarray(lines).save(folder/"landmarks.png")
    print(name,rec["mode"],"crop mean grayscale",mean_y,flush=True)
    if stage=="perception":
        import style_m13
        results=[]
        for run in (1,2):
            with Memory() as mem:
                start=time.perf_counter()
                (ids,_),points,mode,observed=style_m13.infer(before,"RTX 2060")
                elapsed=time.perf_counter()-start
            results.append(dict(photo=name,run=run,seconds=round(elapsed,4),mode=mode,
                                labels_changed=int((ids!=labels).sum()),points_equal=points==rec["landmarks"],
                                inference=observed,**mem.result()))
            print(run,elapsed,mode,mem.result(),flush=True)
        return results
    if stage=="baseline":
        steps=old_steps(pts,extent)
    else:
        ctx=face_guard.context(path,rec)
        save(folder/"context.json",ctx)
        if stage=="probes":
            return probes(folder,before,grid,ctx)
        if stage=="contact":
            if name!="DSC_2692":
                reason="侧脸，拒绝" if rec["mode"]!="detail" else "未标注清晰的下颌选区，跳过"
                return [dict(photo=name,error=reason,review="待确认")]
            if meta["sha256"]!=CONTACT_SOURCE:
                raise ValueError("下颌实验选区与原片不匹配")
            selection=contact_selection(labels.shape)
            Image.fromarray(selection).save(folder/"selection.png")
            grid=face_guard.face_grid(labels,selection,True)
        steps=[m14.read(Path(__file__).resolve().parents[2]/"config"/"natural_jaw.json")["steps"][0]]
        if stage=="contact":
            steps=[contact_step()]
        if rec["mode"]=="detail":
            data=face_guard.perceive(before,grid,ctx,stage=="contact")
            Image.fromarray(data["mask"]).save(folder/"allowed-crop.png")
            Image.fromarray(data["edges"]).save(folder/"fine-edges.png")
            save(folder/"allowed-box.json",data["box"])
    results=[]
    for step in steps:
        op=step["op"]
        plan=dict(pipeline="portrait/1",scope={"region":"face_skin"},steps=[step])
        if stage=="contact":
            # Standalone digest for this fixture. Live projects supply their own selection ID.
            plan["scope"]=dict(selection=digest(selection))
        save(folder/(op+".json"),plan)
        data=dict(photo=name,op=op,review="待确认",crop_mean_gray=mean_y)
        after=before.copy()
        with Memory() as mem:
            start=time.perf_counter()
            try:
                if stage=="baseline":
                    pp.validate(plan)
                    pp.apply_step(after,grid,skin,rec["landmarks"],step)
                else:
                    pp.validate(plan)
                    data["geometry"]={}
                    pp.apply_step(after,grid,skin,rec["landmarks"],step,face_ctx=ctx,geometry=data["geometry"])
            except ValueError as exc:
                data.update(error=str(exc))
            data.update(seconds=round(time.perf_counter()-start,4))
        data.update(mem.result())
        if "error" not in data:
            data.update(audit(before,after,labels,feature,grid))
            if stage=="contact":
                data["edge_samples"]=edge_measure(before,after)
                evidence(folder,"jaw-zoom",before,after,[3170,2672,3400,2888])
            if stage in ("guarded","contact"):
                bundle=folder/"face-replay"
                face_replay.freeze(bundle,before,after,grid,ctx,step,data["geometry"])
                start=time.perf_counter()
                data["exact_replay"]=np.array_equal(after,face_replay.replay(bundle,before))
                data["replay_seconds"]=round(time.perf_counter()-start,4)
            evidence(folder,op,before,after,box)
        results.append(data)
        save(folder/(op+"-checks.json"),data)
        print(json.dumps(data,ensure_ascii=False),flush=True)
    return results


def sheet(folder,op):
    page=Image.new("RGB",(1050,375*len(SAMPLES)),"#191c21")
    draw=ImageDraw.Draw(page)
    for i,photo in enumerate(SAMPLES):
        y=i*375
        file=folder/photo/(op+".png")
        line="Before  /  After  /  Absolute difference x5     Review pending"
        if not file.exists():
            file=folder/photo/"landmarks.png"
            line="Landmarks only  /  Refused  /  See checks JSON"
        with Image.open(file) as image:
            image.thumbnail((1050,345))
            page.paste(image,(0,y+24))
        draw.text((10,y+4),photo+"    "+op+"    "+line)
    page.save(folder/(op+"-sheet.png"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--stage",choices=["baseline","guarded","perception","probes","contact"],default="baseline")
    args=parser.parse_args()
    args.out.mkdir(parents=True)
    results=[]
    models={file.name:digest(file.read_bytes()) for file in (POSE,MODEL)}
    if models!={POSE.name:POSE_SHA,MODEL.name:SHA}:
        raise ValueError("unexpected model hash")
    for name in SAMPLES:
        results.extend(sample(name,args.out/name,args.stage))
    if args.stage in ("guarded","baseline"):
        for op in sorted({row["op"] for row in results}):
            sheet(args.out,op)
    save(args.out/"summary.json",dict(stage=args.stage,models=models,results=results,
         cv2=cv2.__version__,numpy=np.__version__,vram="nvidia-smi board 0, MiB, 100 ms",review="待确认"))


if __name__=="__main__":
    main()
