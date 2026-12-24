"""M3.6 paired jaw tests on native originals, with no Desk writes."""
import argparse
from pathlib import Path
import time
from unittest.mock import patch

import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

import benchmark_face as bench
import benchmark_jaw as jaw
import face_guard
import face_replay
import face_slim
import jaw_mesh
import style_m13
from retouch_core import check

FIXTURES={
    "DSC_2710":("8a24b38626aa325f75ee7724f0b3e1dcc2dfdbf607c46144931f6f13ed810dce",
                (2149,2825),10,[(285,351),(336,348),(388,330),(395,385),(352,422),(297,436)]),
    "DSC_2713":("41450a42ad9f24e0a0df24969a7cf7dd6e603f057f81693a70da453a6c843c3e",
                (2122,2557),10,[(361,371),(425,297),(476,324),(449,388),(401,411),(385,392)]),
    "DSC_2721":("b9ad8de33640e523846911b75ea26e669a11d39d30a767592e0aa65e34049304",
                (2290,2568),6,[(143,354),(193,356),(283,406),(290,458),(242,446),(168,398)]),
    "DSC_2729":("b4e7fe800ad3848bd78cea674a09b6283f2bcc23c9913fb9a3456bca3bc6e899",
                (1949,2728),6,[(138,228),(219,259),(247,338),(209,335),(150,297)])
}

OTHER_SIDES={
    "DSC_2710":(6,[[140,335],[186,354],[236,358],[273,370],[262,437],[172,413]]),
    "DSC_2721":(10,[[320,392],[434,324],[484,326],[458,431],[352,451]])
}


def texture_shift(before,after,points,normal):
    """Local RGB matching along the *fixed* measurement normal, in quarter pixels."""
    rays=np.arange(-10,10.01,.25)
    dy,dx=np.mgrid[-4:5,-4:5]
    offsets=np.stack((dx,dy),axis=2).reshape(-1,2)
    pos=points[:,None,:]+offsets
    ref=cv2.remap(before,pos.astype(np.float32),None,cv2.INTER_LINEAR)[...,:3].astype(np.float32)
    samples=pos[:,None,:,:]+normal*rays[:,None,None]
    trial=cv2.remap(after,samples.reshape(-1,len(offsets),2).astype(np.float32),None,cv2.INTER_LINEAR)
    diff=trial[...,:3].reshape(len(points),len(rays),-1,3)-ref[:,None,:,:]
    loss=np.mean(diff*diff,axis=(2,3))
    return rays[np.argmin(loss,axis=1)].tolist()


def compare_motion(frame,after,stats):
    xy,edge=jaw.profiles(frame,"DSC_2692")
    normal=np.array([.7,-1])/np.hypot(.7,1)
    texture=np.asarray(texture_shift(frame,after,xy,normal))
    shifts=jaw.profiles(after,"DSC_2692")[1]-edge
    return dict(texture_px=texture.tolist(),median_texture=float(np.median(texture)),
                second_difference_rms=float(np.sqrt(np.mean(np.diff(texture,2)**2))),
                texture_search_boundary=np.flatnonzero(abs(texture)>=10).tolist(),
                gradient_px=shifts.tolist(),median_gradient=float(np.median(shifts)),
                gradient_unreliable=np.flatnonzero(abs(shifts)>stats["max_motion_px"]+.25).tolist())


def curve_only(view,adjust,contact,*,mesh_input):
    """Diagnostic only. Retain v2 attenuation and exchange only the control field."""
    field,marks=face_slim.curve_field(view,*mesh_input,adjust)
    displace=field.displace
    field.displace=lambda x,y,weight:displace(x,y,None)
    return field,marks


def trial(name,frame,ctx,labels,requested,index,folder):
    folder.mkdir()
    Image.fromarray(requested).save(folder/"selection.png")
    grid=face_guard.face_grid(labels,requested,True)
    size=np.array(frame.shape[1::-1])
    features=bench.features(np.array(ctx["points"])*(size-1),size)
    step=bench.contact_step()
    if index==10:
        step["adjust"]=dict(jaw_width=-2,right=0)
    rows=[]
    crop=[3170,2672,3400,2888] if name=="DSC_2692" else None
    for tag in (("v2","curve-only","v3") if crop else ("v2","v3")):
        recipe=dict(step,version=jaw_mesh.CURVE if tag=="v3" else jaw_mesh.VERSION)
        row=dict(variant=tag,review="待确认")
        if tag!="curve-only":
            row["step"]=recipe
        rows.append(row)
        after=frame.copy()
        start=time.perf_counter()
        try:
            if tag=="curve-only":
                with patch.object(face_slim,"field_for",curve_only):
                    stats=face_slim.render(after,grid,ctx,recipe)
            else:
                stats=face_slim.render(after,grid,ctx,recipe)
        except ValueError as exc:
            row.update(error=str(exc),unchanged=np.array_equal(after,frame),
                       seconds=round(time.perf_counter()-start,4))
            check(row["unchanged"],"rejected step changed input")
            continue
        row["seconds"]=round(time.perf_counter()-start,4)
        row["geometry"]=stats
        row.update(bench.audit(frame,after,labels,features,grid))
        check(not any(row[k] for k in ("features_changed","outside_changed","alpha_changed",
                                       "nonopaque_changed","new_clipped")),"failed image check")
        check(not any(row["changed_by_label"][k] for k in ("hair","clothes","background","accessories")),
              "changed non-skin label")
        if crop:
            row["motion"]=compare_motion(frame,after,stats)
        bench.evidence(folder,tag,frame,after,crop or stats["box"])
        if tag!="curve-only":
            bundle=folder/(tag+"-replay")
            face_replay.freeze(bundle,frame,after,grid,ctx,recipe,stats)
            row["replay_equal"]=np.array_equal(face_replay.replay(bundle,frame),after)
            tiled=frame.copy()
            face_slim.render(tiled,grid,ctx,recipe,tile=127)
            row["tile_equal"]=np.array_equal(tiled,after)
            del tiled
            check(row["replay_equal"] and row["tile_equal"],"tile or offline replay mismatch")
    bench.save(folder/"checks.json",rows)
    return rows


def region(shape,poly,offset):
    g=np.zeros(shape,np.uint8)
    cv2.fillPoly(g,[np.rint((np.array(poly)*2+offset)/[5504,8256]*1024).astype(np.int32)],255)
    return g


def run(name,folder,previous):
    folder.mkdir()
    src=bench.INPUTS/(name+".png")
    meta=bench.m14.metadata(src)[0]
    frame=bench.m14.load(src,False)
    row=dict(photo=name,source=meta,review="待确认",trials={})
    cases={}
    if name in FIXTURES:
        sha,offset,index,poly=FIXTURES[name]
        check(meta["sha256"]==sha,"fixture mismatch")
        start=time.perf_counter()
        (labels,_),points,mode,info=style_m13.infer(frame,"RTX 2060")
        ctx=dict(mode=mode,points=points,models=face_guard.MODELS,score=info["landmark_score"],source=meta)
        if mode=="detail":
            ctx=jaw_mesh.attach(ctx,src,dict(version=jaw_mesh.CURVE))
        row.update(perception_seconds=round(time.perf_counter()-start,4),inference=info)
        cases["selected"]=(index,region(labels.shape,poly,offset))
        if name in OTHER_SIDES:
            index,poly=OTHER_SIDES[name]
            cases["other"]=(index,region(labels.shape,poly,offset))
    else:
        path=bench.PROCESSED/"review-local"/"refined"/"m1.7.1"/meta["sha256"][:24]/"detail"/"recipe.json"
        rec,(labels,_)=bench.m14.frozen(path,meta,bench.m14.VERSION)
        ctx=face_guard.context(path,rec)
        old=previous/name
        prior=face_guard.read(old/"checks.json")
        check(prior["source"]==meta,"sample mismatch")
        if ctx["mode"]=="detail":
            mesh=face_guard.read(old/"mesh.json")
            check(mesh["oval"]==jaw_mesh.OVAL,"unexpected mesh topology")
            ctx["mesh"]=dict(sha256=jaw_mesh.MODEL["sha256"],presence_logit=prior["presence_logit"],
                             oval=np.array(mesh["points"])[mesh["oval"]].round(4).tolist())
            cases["selected"]=(6 if name=="DSC_2692" else 10,np.array(Image.open(old/"selection.png")))
            if name=="DSC_2718":
                poly=[[350,280],[426,196],[636,256],[655,447],[430,460],[337,356]]
                cases["other"]=(6,region(labels.shape,np.array(poly)/2,[1790,2910]))
    bench.save(folder/"context.json",ctx)
    Image.fromarray(labels).save(folder/"labels.png")
    if ctx["mode"]!="detail":
        try:
            jaw_mesh.attach(ctx,src,dict(version=jaw_mesh.CURVE))
        except ValueError as exc:
            row["refused"]=str(exc)
            return row
        raise AssertionError("side view passed")
    for tag,(index,grid) in cases.items():
        row["trials"][tag]=trial(name,frame,ctx,labels,grid,index,folder/tag)
    if name=="DSC_2692":
        check(row["trials"]["selected"][0]["pixel_sha256"]==prior["steps"][1]["pixel_sha256"],
              "v2 regression")
    return row


def comparison(folder,out):
    """Summarize the native panels and fixed-normal texture measurements."""
    rows=face_guard.read(folder/"checks.json")
    ref,new=rows[0],rows[-1]
    canvas=Image.new("RGB",(1050,728),"#151b22")
    draw=ImageDraw.Draw(canvas)
    def label(x,y,value,size=17,fill="#e7ebef"):
        font=ImageFont.truetype("msyh.ttc",size)
        draw.text((x,y),value,fill=fill,font=font)
    label(30,18,"DSC_2692   /   下颌局部对照",25)
    label(842,24,"同选区   ·   审美待确认",17,"#f6c578")
    with Image.open(folder/"v2.png") as first,Image.open(folder/"v3.png") as last:
        w,h=first.width//3,first.height
        for i,(name,im,start) in enumerate([("原片",first,0),("单点   /   v2",first,w),("多点与独立羽化   /   v3",last,w)]):
            x=30+335*i
            label(x,68,name)
            canvas.paste(im.crop((start,0,start+w,h)).resize((320,300),Image.Resampling.LANCZOS),(x,100))
    label(30,423,"沿固定法线测量纹理内移量（像素）",19)
    for y in (0,2,4,6):
        height=640-26*y
        label(36,height-11,str(y),15)
        draw.line((62,height,1018,height),fill="#364451")
    for i,(row,color) in enumerate(((ref,"#ffb469"),(new,"#55dcd0"))):
        m=row["motion"]
        label(560+i*235,425,row["variant"]+"  中位数  "+str(m["median_texture"])+" px",17,color)
        values=m["texture_px"]
        pts=[(65+int(k*950/(len(values)-1)),640-round(v*26)) for k,v in enumerate(values)]
        draw.line(pts,fill=color,width=3)
        for x,y in pts:
            draw.ellipse((x-4,y-4,x+4,y+4),fill=color)
    for i in (1,6,12,18,24):
        label(60+int((i-1)*950/23),649,str(i),14)
    label(30,683,"横轴为 24 条测量剖面的编号。第 13 条的亮度峰发生切换，图中使用纹理匹配结果。",16,"#b8c6d0")
    with out.open("xb") as stream:
        canvas.save(stream,format="PNG")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--plot",type=Path,help="render an existing comparison directory to a new PNG")
    cli.add_argument("--previous",type=Path,default=Path("local/checks/m35-mesh-02"))
    args=cli.parse_args()
    if args.plot:
        comparison(args.plot/"DSC_2692"/"selected",args.out)
        raise SystemExit(0)
    check(face_guard.read(args.previous/"summary.json")["model"]["sha256"]==jaw_mesh.MODEL["sha256"],
          "mesh mismatch")
    args.out.mkdir(parents=True)
    rows=[]
    for name in (*bench.SAMPLES,*FIXTURES):
        with bench.Memory() as mem:
            row=run(name,args.out/name,args.previous)
        row.update(mem.result())
        rows.append(row)
        print(name,[(k,v[-1].get("error","rendered")) for k,v in row["trials"].items()],
              row.get("refused",""),flush=True)
    bench.save(args.out/"summary.json",dict(results=rows,review="待确认"))
