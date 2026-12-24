"""Compare v4 with frozen M3.6 trials. Only crops and replay evidence are written."""
import argparse
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image

import benchmark_curve as curve
import benchmark_face as bench
import face_guard as guard
import face_replay
import face_slim
import jaw_mesh
import jaw_shadow
from retouch_core import check

# Fixed original-image crops, reference jaw traces and protected polygons in crop pixels.
FIXED={
    "DSC_2692":("9cd192500d134318511f62db18b52d46c49c0473ef9e60b37373da2a5e67ab05",
        (3138,2627,3445,2935),[(108,122),(150,166),(202,195)],
        dict(hair=[[0,0],[131,0],[131,108],[103,103],[0,66]],
             fingers=[[0,280],[91,273],[191,236],[259,213],[306,202],[306,307],[0,307]],
             cord=[[0,226],[51,188],[24,265],[0,280]])),
    "DSC_2721":("b9ad8de33640e523846911b75ea26e669a11d39d30a767592e0aa65e34049304",
        (2509,3208,2940,3556),[(136,118),(222,177),(305,223)],
        dict(earring=[[0,39],[53,62],[41,113],[0,140]],
             necklace=[[0,106],[32,99],[115,173],[148,176],[236,253],[322,306],[430,337],[430,347],[0,347]],
             lips=[[195,0],[430,0],[430,89],[299,80]])),
    "DSC_2729":("b4e7fe800ad3848bd78cea674a09b6283f2bcc23c9913fb9a3456bca3bc6e899",
        (2160,3119,2516,3475),[(86,174),(157,216),(225,244)],
        dict(hair=[[0,84],[69,181],[88,216],[146,268],[202,355],[0,355]],
             lips=[[157,0],[355,0],[355,111],[234,98],[157,58]]))
}


def inspect(folder,name,sha,before,after):
    expected,box,line,polys=FIXED[name]
    check(expected==sha,"reference mismatch")
    l,t,r,b=box
    a,z=before[t:b,l:r],after[t:b,l:r]
    changed=np.any(a!=z,axis=2)
    counts={}
    overlay=a.copy()
    for key,poly in polys.items():
        mask=cv2.fillPoly(np.zeros(changed.shape,np.uint8),[np.int32(poly)],1)
        counts[key]=int((changed & (mask>0)).sum())
        cv2.polylines(overlay,[np.int32(poly)],True,(255,30,30),2)
    cv2.polylines(overlay,[np.int32(line)],False,(0,255,255),1)
    Image.fromarray(overlay[...,:3]).save(folder/"reference.png")
    check(not any(counts.values()),"protected polygon changed")
    bench.evidence(folder,"comparison",before,after,box)
    x,y=np.array(line).T
    xs=np.linspace(x[0],x[-1],33)
    points=np.column_stack((xs,np.interp(xs,x,y)))+[l,t]
    normal=np.array([y[-1]-y[0],x[0]-x[-1]])
    shifts=curve.texture_shift(before,after,points,normal/np.linalg.norm(normal))
    return dict(protected_changed=counts,texture_px=shifts,median_px=float(np.median(shifts)),
                search_limit=int((np.abs(shifts)>=10).sum()))


def coverage(shifts):
    shifts=np.array(shifts)
    def longest(limit):
        idx=np.flatnonzero(shifts>=limit)
        return max(map(len,np.split(idx,np.flatnonzero(np.diff(idx)>1)+1)))
    return dict(inward=int((shifts>0).sum()),longest_quarter_px=longest(.25),
                longest_one_px=longest(1),median_px=float(np.median(shifts)),
                peak_px=float(shifts.max()),outward=int((shifts<0).sum()))


def trace(frame,grid,ctx,step,name):
    _,box,line,_=FIXED[name]
    x,y=np.array(line).T
    xs=np.linspace(x[0],x[-1],33)
    xy=np.column_stack((xs,np.interp(xs,x,y)))+box[:2]
    view=guard.perceive(frame,grid,ctx,True,shadow=step["adjust"],
                        extend=step["version"]==jaw_shadow.EXTENDED)
    i,j=np.rint(xy-view["box"][:2]).astype(int).T
    dist=cv2.distanceTransform(view["mask"],cv2.DIST_L2,5)
    gx,gy=np.floor((xy+.5)*1024/frame.shape[1::-1]).astype(int).T
    return dict(selected=int((grid[gy,gx]>0).sum()),edge=int(view["edges"][j,i].sum()),
                released=int(view["released"][j,i].sum()),clearance_px=dist[j,i].round(2).tolist())


def trial(folder,name,frame,ctx,labels,requested,prior,version=jaw_shadow.VERSION):
    folder.mkdir()
    grid=guard.face_grid(labels,requested,True)
    step=dict(prior["step"],version=version)
    row=dict(step=step,v3=prior.get("error","rendered"))
    after=frame.copy()
    start=time.perf_counter()
    try:
        stats=face_slim.render(after,grid,ctx,step)
    except ValueError as exc:
        row.update(error=str(exc),seconds=time.perf_counter()-start,unchanged=np.array_equal(frame,after))
        check(row["unchanged"],"non-atomic refusal")
        x,y,w,h=cv2.boundingRect(grid)
        size=np.array(frame.shape[1::-1])
        l,t=np.maximum(0,np.array([x,y])*size//1024-65)
        r,b=np.minimum(size,np.array([x+w,y+h])*size//1024+65)
        Image.fromarray(frame[t:b,l:r,:3]).save(folder/"refused.png")
        return row
    row.update(geometry=stats,seconds=time.perf_counter()-start)
    size=np.array(frame.shape[1::-1])
    features=bench.features(np.array(ctx["points"])*(size-1),size)
    row.update(bench.audit(frame,after,labels,features,grid))
    check(not any(row[k] for k in ("features_changed","outside_changed","alpha_changed",
                                   "nonopaque_changed","new_clipped")),"failed pixel check")
    check(not any(row["changed_by_label"][k] for k in ("hair","clothes","background","accessories")),
          "non-skin change")
    if "pixel_sha256" in prior and not stats["shadow_reclassified"]:
        check(prior["pixel_sha256"]==row["pixel_sha256"],"unexplained v3 drift")
    row.update(inspect(folder,name,ctx["source"]["sha256"],frame,after))
    if version==jaw_shadow.EXTENDED:
        row["coverage"]=coverage(row["texture_px"])
        old=dict(step,version=jaw_shadow.VERSION)
        row["v4_trace"]=trace(frame,grid,ctx,old,name)
        row["v5_trace"]=trace(frame,grid,ctx,step,name)
    bundle=folder/"face-replay"
    face_replay.freeze(bundle,frame,after,grid,ctx,step,stats)
    row["replay_equal"]=np.array_equal(face_replay.replay(bundle,frame),after)
    tiled=frame.copy()
    face_slim.render(tiled,grid,ctx,step,tile=127)
    row["tile_equal"]=np.array_equal(tiled,after)
    check(row["replay_equal"] and row["tile_equal"],"replay or tiling mismatch")
    return row


def run(root,folder,prior,version=jaw_shadow.VERSION):
    name=prior["photo"]
    src=bench.INPUTS/(name+".png")
    ctx=guard.read(root/"context.json")
    check(bench.m14.metadata(src)[0]["sha256"]==prior["source"]["sha256"]==ctx["source"]["sha256"],
          "input mismatch")
    row=dict(photo=name,source=ctx["source"],trials={})
    if ctx["mode"]!="detail":
        try:
            jaw_mesh.attach(ctx,src,dict(version=version))
        except ValueError as exc:
            return dict(row,refused=str(exc))
        raise AssertionError("unsafe profile")
    labels=np.array(Image.open(root/"labels.png"))
    ctx=jaw_shadow.freeze(ctx,labels)
    frame=bench.m14.load(src,False)
    for tag,rows in prior["trials"].items():
        selection=np.array(Image.open(root/tag/"selection.png"))
        row["trials"][tag]=trial(folder/tag,name,frame,ctx,labels,selection,rows[-1],version)
    return row


def plot_coverage(root,baseline,out):
    """Render previously checked crops and the identical 33-point traces."""
    from PIL import ImageDraw,ImageFont
    panel=Image.new("RGB",(1024,752),"#141d28")
    draw=ImageDraw.Draw(panel)
    def label(x,y,text,size=16,color="#eaf1fa"):
        draw.text((x,y),text,font=ImageFont.truetype("msyh.ttc",size),fill=color)
    label(30,16,"DSC_2692    /    下颌连续位移",24)
    label(779,23,"原尺寸局部   ·   审美待确认",16,"#f1c87c")
    case=Path("DSC_2692")
    folder=root/case/"selected"
    with Image.open(folder/"comparison.png") as first,Image.open(folder/"v4-v5.png") as pair:
        w,h=first.width//3,first.height
        for i,(title,src,start) in enumerate([("原片",first,0),("v4    /    原有保护",pair,0),
                                            ("v5    /    连续阴影扩展",pair,w)]):
            x=30+328*i
            label(x,63,title)
            panel.paste(src.crop((start,0,start+w,h)),(x,94))
    label(30,425,"沿参考线的纹理内移量（像素）",19)
    for v in range(0,9,2):
        y=660-v*23
        label(31,y-11,str(v))
        draw.line((58,y,985,y),fill="#394757")
    for i,(path,color) in enumerate([(baseline,"#ffb469"),(root,"#55dcd0")]):
        row=guard.read(path/case/"checks.json")["trials"]["selected"]
        values=row["texture_px"]
        count=coverage(values)["longest_one_px"]
        label(510+240*i,427,f"v{4+i}    连续 ≥1 px    {count} / 33",16,color)
        pts=[(60+round(k*920/32),660-round(value*23)) for k,value in enumerate(values)]
        draw.line(pts,fill=color,width=3)
        for x,y in pts:
            r=5-2*i
            draw.ellipse((x-r,y-r,x+r,y+r),fill=color)
    for k in range(0,33,4):
        label(54+round(k*920/32),668,str(k+1),14)
    label(30,710,"横轴为同一条局部参考线上从左到右的 33 个采样点。两条曲线重叠处的位移相同。",16,"#bdcddd")
    with out.open("xb") as stream:
        panel.save(stream,format="PNG")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--previous",type=Path,default=Path("local/checks/m36-curve-01"))
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--compare-v4",type=Path,help="test v5 against this frozen M3.7 directory")
    args=parser.parse_args()
    version=jaw_shadow.EXTENDED if args.compare_v4 else jaw_shadow.VERSION
    args.out.mkdir(parents=True)
    results=[]
    for prior in guard.read(args.previous/"summary.json")["results"]:
        name=prior["photo"]
        folder=args.out/name
        folder.mkdir()
        with bench.Memory() as mem:
            row=run(args.previous/name,folder,prior,version)
        if args.compare_v4:
            baseline=guard.read(args.compare_v4/name/"checks.json")
            check(row["source"]==baseline["source"] and row["trials"].keys()==baseline["trials"].keys(),
                  "fixture mismatch")
            check(row.get("refused")==baseline.get("refused"),"profile outcome changed")
            for tag,item in row["trials"].items():
                old=baseline["trials"][tag]
                check(dict(item["step"],version=jaw_shadow.VERSION)==old["step"],"recipe mismatch")
                if "error" in old:
                    item["v4_error"]=old["error"]
                    check("error" in item,"previously rejected selection requires review")
                    continue
                check("error" not in item,"lost v4 selection")
                item["v4_coverage"]=coverage(old["texture_px"])
                item["v4_equal"]=old["pixel_sha256"]==item["pixel_sha256"]
                bundle=args.compare_v4/name/tag/"face-replay"
                frame=bench.m14.load(bench.INPUTS/(name+".png"),False)
                before=face_replay.replay(bundle,frame)
                after=face_replay.replay(folder/tag/"face-replay",frame)
                check(bench.digest(before)==old["pixel_sha256"],"v4 replay drift")
                bench.evidence(folder/tag,"v4-v5",before,after,FIXED[name][1])
        row.update(mem.result())
        bench.save(folder/"checks.json",row)
        results.append(row)
        print(name,row.get("refused"),[v.get("error","rendered") for v in row["trials"].values()],flush=True)
    bench.save(args.out/"summary.json",dict(results=results,review="待确认"))
    if args.compare_v4:
        plot_coverage(args.out,args.compare_v4,args.out/"coverage.png")
