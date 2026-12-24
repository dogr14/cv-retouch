"""M1.3 adaptive pearl portrait. GPU setup once, frozen CPU replay or retune."""
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid
import cv2

from PIL import Image
from retouch import Parser, display, load, metadata, write_json
from studio import read, overview, ICC
from style import notebook, save_comparison, checks
from style_core import digest, safe_clip
from style_m11 import segment, save_maps, restore_maps
import portrait_masks
from parts_gpu import locate
from region_grade import samples, features, measure, SKIN, grid_indices
from pearl_core import (VERSION, DEFAULT, geometry, local_maps, render, validate,
                        FACE, BODY, np, check)


def parse():
    parser=Parser(description=__doc__)
    subs=parser.add_subparsers(dest="command",required=True)
    subs.add_parser("registry")
    for command in ("apply","replay","retune"):
        sub=subs.add_parser(command)
        sub.add_argument("--input",type=Path,required=True)
        sub.add_argument("--out",type=Path,required=True)
        sub.add_argument("--full",action="store_true")
        if command=="apply":
            sub.add_argument("--gpu",default="RTX 2060")
            sub.add_argument("--legacy-masks",action="store_true")
            sub.add_argument("--profile",type=Path)
        else:
            sub.add_argument("--recipe",type=Path,required=True)
        if command!="replay":
            sub.add_argument("--edits",type=Path,required=command=="retune")
    return parser.parse_args()


def infer(image,gpu,*,fine=True):
    thumb=overview(image)
    alpha=thumb[:,:,3] if thumb.shape[2]==4 else None
    xy,scores,pose=locate(np.asarray(display(thumb)),alpha,gpu)
    face=xy[23:91]/(np.array(thumb.shape[1::-1])-1)
    score=float(np.median(scores[23:91]))
    if fine:
        (ids,weight),info=portrait_masks.segment(image,gpu,face,score)
    else:
        (ids,weight),info=segment(image,gpu,False)
    info["pose"]=pose
    mode=geometry(face,score,ids)
    points=face.tolist() if mode!="locked" else []
    info["face_guard"]=mode
    info["landmark_score"]=score if np.isfinite(score) else None
    return local_maps(ids,weight,points,mode),points,mode,info


def check_pixels(before,after,maps,effect):
    ids,weights=maps
    h,w=effect.shape
    xs=grid_indices(w)
    counts={"face":0,"body":0,"protected":0}
    for top in range(0,h,256):
        a,b=before[top:top+256],after[top:top+256]
        ix=np.ix_(grid_indices(h,top,top+len(a)),xs)
        labels=ids[ix]
        fixed=(weights[ix]==0)|((labels!=FACE)&(labels!=BODY))
        if a.shape[2]==4:
            check(np.array_equal(a[:,:,3],b[:,:,3]),"alpha changed")
            fixed|=a[:,:,3]!=np.iinfo(a.dtype).max
        r,g,blue=cv2.split(cv2.absdiff(a,b))[:3]
        diff=cv2.max(cv2.max(r,g),blue)
        check(np.array_equal(diff,effect[top:top+len(a)]),"influence mismatch")
        check(not np.any(diff[fixed]),"protected pixels changed")
        counts["protected"]+=int(fixed.sum())
        for k,label in (("face",FACE),("body",BODY)):
            counts[k]+=int(np.count_nonzero((diff>0)&(labels==label)))
    return counts


def operation(opt,folder):
    start=time.perf_counter()
    source,info=metadata(opt.input)
    image=load(opt.input,False)
    decoded=time.perf_counter()
    report=dict(engine=VERSION,source=source,input_info=info,revision=1,session_id=uuid.uuid4().hex,
                command=opt.command,warnings=[])
    if opt.command=="apply":
        profile=read(opt.profile) if opt.profile else dict(engine=VERSION,parameters=DEFAULT)
        maps,points,mode,report["inference"]=infer(image,opt.gpu,fine=not getattr(opt,"legacy_masks",False))
    else:
        rec=read(opt.recipe)
        signature=rec.pop("digest")
        check(digest(rec)==signature,"recipe digest mismatch")
        check(rec["source"]==source,"recipe input mismatch")
        maps=restore_maps(opt.recipe,rec["maps"])
        points,mode,profile=rec["landmarks"],rec["mode"],rec["profile"]
        check(mode=="locked" or geometry(points,1,maps[0])==mode,"geometry mismatch")
        report["inference"]=dict(mode="frozen",parent=signature)
    check(profile["engine"]==VERSION,"profile version mismatch")
    params=profile["parameters"]
    validate(params)
    if getattr(opt,"edits",None):
        patch=read(opt.edits)
        check(isinstance(patch,dict),"edits must be a JSON object")
        params={**params,**patch}
        validate(params)
    profile=dict(engine=VERSION,parameters=params,approved_by_user=False)
    report["mode"]=mode
    if mode!="detail":
        report["warnings"].append("face locked" if mode=="locked" else "turned face, fine accents disabled")
    recipe=dict(source=source,profile=profile,landmarks=points,mode=mode,maps=save_maps(folder,maps))
    recipe["digest"]=digest(recipe)
    write_json(folder/"recipe.json",recipe)
    write_json(folder/"profile.json",profile)
    render_start=time.perf_counter()
    result,effect=render(image,maps,points,mode,params)
    rendered=time.perf_counter()
    report["pixels"]=check_pixels(image,result,maps,effect)
    verified=time.perf_counter()
    for zone in ("face","body"):
        if not report["pixels"][zone]:
            report["warnings"].append(zone+": no pixels changed")
    Image.fromarray(effect).save(folder/"delta.png")
    report["before"],report["after"]=checks(image),checks(result)
    guards=[] if safe_clip(report["before"],report["after"]) else ["clipping"]
    report["metrics"]={}
    src,dst=samples(image,maps),samples(result,maps)
    for region,zone in (("face_skin","face"),("body_skin","body")):
        if report["pixels"][zone] and region not in src:
            guards.append(region+".insufficient_samples")
    for k in sorted(SKIN & src.keys()):
        base=features(src[k][0])
        stat=measure(features(dst[k][0]),base,{"L50":[base["L50"],1]},True)
        stat.pop("loss")
        report["metrics"][k]=stat
        guards.extend(k+"."+key for key in stat["guards"])
    if not effect.any() and any(params[k] for k in DEFAULT if k!="body"):
        guards.append("no_effect")
    report["guards_failed"]=guards
    status=report["status"]="rejected" if guards else "pending_review"
    cards=[("Original",display(overview(image))),("M1.3",display(overview(result)))]
    save_comparison(folder,cards)
    evidence=["compare.jpg","report.json"]
    if points:
        h,w=image.shape[:2]
        face=np.array(points)*[w-1,h-1]
        x,y=map(int,np.rint(face[30]))
        radius=int(np.linalg.norm(face[16]-face[0])*.7)
        roi=[max(0,x-radius),max(0,y-radius),min(w,x+radius),min(h,y+radius)]
        report["crop"]=roi
        a,b,c,d=roi
        imgs=[display(im[b:d,a:c]) for im in (image,result)]
        for im in imgs:
            im.thumbnail((650,650),Image.Resampling.LANCZOS)
        pair=Image.new("RGB",(imgs[0].width*2,imgs[0].height))
        for i,im in enumerate(imgs):
            pair.paste(im,(i*im.width,0))
        pair.save(folder/"face.png",icc_profile=ICC)
        evidence.append("face.png")
    report["full_written"]=bool(opt.full and not guards)
    if report["full_written"]:
        Image.fromarray(result).save(folder/"retouched.png",compress_level=3,icc_profile=ICC)
    report["performance"]=dict(input_s=round(decoded-start,3),setup_s=round(render_start-decoded,3),
        render_s=round(rendered-render_start,3),verify_s=round(verified-rendered,3),
        finish_s=round(time.perf_counter()-verified,3))
    if hasattr(opt,"_handoff") and report["full_written"] and opt.command=="apply":
        opt._handoff.update(digest=recipe["digest"],source=source,info=info,image=image,
                            result=result,pixels=report["pixels"],before=report["before"])
    report["seconds"]=round(time.perf_counter()-start,2)
    write_json(folder/"report.json",report)
    notebook(folder,report,[
        ("brief","ok","单人珠光厚涂测试，未记录偏好。",["report.json"]),
        ("masks","ok","冻结语义类别、羽化权重和关键点。",["labels.png","weight.png","recipe.json"]),
        ("tone","ok","冷粉色调与原生光影。",["profile.json"]),
        ("skin","ok","分频柔化和局部高光，面部模式 "+mode,["report.json"]),
        ("balance","ok","每个像素 RGB 最大通道绝对变化，原始 0–255 尺度。",["delta.png"]),
        ("review",status,"检查五官、手部、发丝、饰品和肤色衔接。",evidence),
        ("finish",status,"冻结本次处理配方。",["recipe.json"]+(["retouched.png"] if report["full_written"] else []))])
    return {k:report[k] for k in ("mode","status","warnings","metrics","pixels","seconds","full_written")}


def main(opt):
    if opt.command=="registry":
        return dict(ok=True,engine=VERSION,axes={k:[0,100,1] for k in DEFAULT},defaults=DEFAULT)
    check(not opt.out.exists(),"output already exists")
    opt.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=opt.out.parent) as tmp:
        dest=Path(tmp)/"publish"
        dest.mkdir()
        result=operation(opt,dest)
        dest.rename(opt.out)
    return dict(ok=True,out=str(opt.out),**result)


if __name__=="__main__":
    try:
        print(json.dumps(main(parse()),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),type=type(exc).__name__)))
        sys.exit(1)
