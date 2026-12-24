"""M1.4 paired face calibration over the unchanged M1.3 body pipeline."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

from PIL import Image
import retouch_job
from retouch import Parser, display, load, metadata, write_json
from studio import read, overview, ICC
from source_io import preview, srgb16, srgb_samples, apply_srgb_change
import working_color as work
from precision_io import write_master
from style import notebook, save_comparison, checks
from style_core import digest, safe_clip
from style_m11 import save_maps, restore_maps
from style_m13 import infer, check_pixels
from region_grade import samples, features, measure, SKIN, grid_indices
import pearl_core as base
import local_grade
from pearl_detail import (VERSION, AXES, ZERO, DEFAULT, validate, paired, build, crop,
                          mix, guard_samples, quality, search, np, check)


def parse():
    p=Parser(description=__doc__)
    subs=p.add_subparsers(dest="command",required=True)
    subs.add_parser("registry")
    for name in ("fit","apply","retune","replay"):
        s=subs.add_parser(name)
        s.add_argument("--input",type=Path,required=True)
        retouch_job.add_destination(s)
        s.add_argument("--full",action="store_true")
        if name in ("fit","apply"):
            s.add_argument("--base",type=Path,help="reuse this frame's M1.3 recipe")
            s.add_argument("--gpu",default="RTX 2060")
            s.add_argument("--legacy-masks",action="store_true")
        else:
            s.add_argument("--recipe",type=Path,required=True)
        if name=="fit":
            s.add_argument("--target",type=Path,required=True)
        if name=="apply":
            s.add_argument("--profile",type=Path)
        if name in ("apply","retune"):
            s.add_argument("--edits",type=Path,required=name=="retune")
            s.add_argument("--adapt",action="store_true")
    return p.parse_args()


def frozen(path,source,engine):
    rec=read(path)
    signature=rec.pop("digest")
    check(digest(rec)==signature,"recipe digest mismatch")
    check(rec["source"]==source,"recipe input mismatch")
    check(rec["profile"]["engine"]==engine,"recipe version mismatch")
    maps=restore_maps(path,rec["maps"])
    mode,pts=rec["mode"],rec["landmarks"]
    check((mode=="locked" and not pts) or
          (mode in ("broad","detail") and base.geometry(pts,1,maps[0])==mode),"geometry mismatch")
    return rec,maps


def store_masks(folder,m):
    hashes={}
    for i,k in enumerate(AXES):
        path=folder/(k+".png")
        Image.fromarray(m[:,:,i]).save(path)
        hashes[k]=hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def restore(path,rec,box):
    check(rec["crop"]==box,"unexpected crop")
    layers=[]
    for k in AXES:
        f=path.parent/(k+".png")
        check(hashlib.sha256(f.read_bytes()).hexdigest()==rec["layers"][k],"layer checksum mismatch")
        with Image.open(f) as im:
            check(im.mode=="L" and im.size==(box[2]-box[0],box[3]-box[1]),"invalid detail layer")
            layers.append(np.asarray(im))
    return np.stack(layers,axis=2)


def adapt(params,guard):
    attempts=[]
    for fraction in (1,.85,.7,.5,.25,0):
        candidate={**params,"blush":round(params["blush"]*fraction)}
        review=quality(guard,candidate)
        attempts.append(dict(parameters=candidate,guards=review["guards"]))
        if not review["guards"]:
            return candidate,attempts
    attempts.append(dict(parameters=ZERO,guards=quality(guard,ZERO)["guards"]))
    return ZERO.copy(),attempts


def face_sheet(folder,images):
    cards=[]
    for im in images:
        card=display(im)
        card.thumbnail((520,520),Image.Resampling.LANCZOS)
        cards.append(card)
    w,h=cards[0].size
    canvas=Image.new("RGB",(w*len(cards),h))
    for i,card in enumerate(cards):
        canvas.paste(card,(w*i,0))
    canvas.save(folder/"face.png",icc_profile=ICC)


def protect_maps(maps,excluded):
    if excluded is None:
        return maps
    check(excluded.dtype==np.bool_ and excluded.shape==(1024,1024),"invalid protection grid")
    return maps[0],np.where(excluded,0,maps[1]).astype(np.uint8)


def protect_details(masks,excluded,box,w,h):
    if excluded is not None:
        l,t,r,b=box
        masks[excluded[np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))]]=0


def run(opt,folder):
    start=time.perf_counter()
    # One-shot transfer from Desk.process. Never reuse a mutable frame across jobs.
    shared=vars(opt).pop("_handoff",None) if hasattr(opt,"_handoff") else None
    if shared:
        check(opt.command=="apply" and opt.base and not getattr(opt,"edits",None)
              and getattr(opt,"excluded",None) is None,"invalid base transfer")
        source,info,img=shared["source"],shared["info"],shared["image"]
        with opt.input.open("rb") as f:
            check(hashlib.file_digest(f,"sha256").hexdigest()==source["sha256"],"source changed")
    else:
        source,info=metadata(opt.input)
        if opt.command not in ("replay","retune"):
            img=load(opt.input,False)
    warnings=[]
    report=dict(engine=VERSION,command=opt.command,source=source,input_info=info,
                session_id=uuid.uuid4().hex,revision=1,warnings=warnings)
    working,legacy="sRGB",False
    refit=opt.command=="fit"
    replay=opt.command in ("replay","retune")
    if replay or opt.base:
        path=opt.recipe if replay else opt.base
        rec,maps=frozen(path,source,VERSION if replay else base.VERSION)
        if replay:
            depth=rec.get("working_depth",8)
            check(type(depth)==int and depth in (8,16),"无效的精修工作位深")
            work.recipe_space(rec)
            if depth==16 or getattr(opt,"high_precision",False):
                working,legacy=work.bind(opt,rec,report)
                img=load(opt.input,False,high_precision=True,working_profile=working,legacy=legacy)
            else:
                img=load(opt.input,False)
        mode,points=rec["mode"],rec["landmarks"]
        base_params=rec["base"] if replay else rec["profile"]["parameters"]
        report["inference"]=dict(mode="frozen",parent=read(path)["digest"])
    else:
        maps,points,mode,report["inference"]=infer(img,opt.gpu,fine=not getattr(opt,"legacy_masks",False))
        base_params=base.DEFAULT
    if replay:
        profile=rec["profile"]
    elif getattr(opt,"profile",None):
        profile=read(opt.profile)
        if not opt.base:
            base_params=profile["base"]
    else:
        profile=dict(engine=VERSION,base=base_params,parameters=DEFAULT)
    check(profile["engine"]==VERSION and profile["base"]==base_params,"profile/base mismatch")
    if opt.command=="retune" and getattr(opt,"base_edits",None) is not None:
        base.validate(opt.base_edits)
        base_params=dict(opt.base_edits)
    params=profile["parameters"]
    validate(params)
    if getattr(opt,"edits",None):
        patch=read(opt.edits)
        check(isinstance(patch,dict),"expected JSON object")
        params={**params,**patch}
        validate(params)
    excluded=getattr(opt,"excluded",None)
    if excluded is not None:
        check(opt.command=="retune","protection edits require retune")
        maps=protect_maps(maps,excluded)
        report["protection_cells"]=int(excluded.sum())
        Image.fromarray(excluded.astype(np.uint8)*255).save(folder/"protection.png")
    report["mode"]=mode
    if working!="sRGB":
        native=img
        img=srgb16(native,working,legacy)
        report["portrait_calibration"]="sRGB"
    if shared:
        check(shared["digest"]==report["inference"]["parent"],"base transfer mismatch")
        result=shared["result"]
        report["base_pixels"]=shared["pixels"]
    else:
        result,effect=base.render(img,maps,points,mode,base_params)
        report["base_pixels"]=check_pixels(img,result,maps,effect)
        del effect
    base_ready=time.perf_counter()
    layers={}
    changed=0
    box=None
    evidence=["compare.jpg","report.json"]
    if points:
        box,_,span=crop(img,points)
        l,t,r,b=box
        roi=np.s_[t:b,l:r]
        previous=result[roi].copy()
        if mode=="detail" and (span<95 or (r-l)*(b-t)>11_000_000):
            mode="scale_skip"
    if refit:
        check(mode=="detail","fit needs a sufficiently large frontal face")
    if mode=="detail":
        if replay:
            masks=restore(opt.recipe,rec,box)
        else:
            box,masks=build(img,maps,points)
        if img.dtype==np.uint16 and img.shape[2]==4:
            # The frozen proxy can round 65534 to opaque. Never paint these pixels.
            masks[img[roi][:,:,3]!=65535]=0
        protect_details(masks,excluded,box,img.shape[1],img.shape[0])
        layers=store_masks(folder,masks)
        for i,k in enumerate(AXES):
            if not masks[:,:,i].any():
                warnings.append(k+": insufficient evidence")
        guard=guard_samples(img,result,box,masks,maps)
        baseline=previous[:,:,:3]
        if refit:
            target=load(opt.target,False)
            report["alignment"]=dict(frame=paired(img,target))
            target_crop=target[roi].copy()
            del target
            report["alignment"]["face"]=paired(img[roi],target_crop,local=True)
            chosen,log=search(baseline,target_crop[:,:,:3],masks,guard)
            params=chosen["parameters"]
            report["fit"]=dict(target=metadata(opt.target)[0],evaluations=len(log),
                               initial=log[0],selected=chosen)
            write_json(folder/"trials.json",log)
        elif getattr(opt,"adapt",False):
            params,report["adaptation"]=adapt(params,guard)
            if len(report["adaptation"])>1:
                warnings.append("attenuated for skin safety")
        face=mix(baseline,masks,params)
        diff=np.any(face!=baseline,axis=2)
        iy,ix=grid_indices(len(img),t,b),grid_indices(img.shape[1],l,r)
        ids,weight=[m[np.ix_(iy,ix)] for m in maps]
        allowed=(ids==base.FACE)&((weight>0)|(masks[:,:,4]>0))
        if img.shape[2]==4:
            allowed &= img[roi][:,:,3]==np.iinfo(img.dtype).max
        check(not np.any(diff&~allowed),"protected region changed")
        changed=int(diff.sum())
        result[roi][:,:,:3]=face
        if refit:
            zone=(ids==base.FACE)&(weight>=128)&allowed
            report["paired_mae"]={k:float(np.abs(im[zone].astype(np.float32)-
                target_crop[:,:,:3][zone]).mean()) for k,im in (("m13",baseline),("m14",face))}
    else:
        warnings.append(mode+": M1.4 detail disabled, preserving base render")
    if working!="sRGB":
        # Reuse the calibrated projection for the contact sheet. Reprojecting
        # the original at native resolution would repeat the same ICC work.
        before=display(overview(img))
        if points:
            face_before=preview(img[roi],"sRGB")
        apply_srgb_change(native,img,result,working,legacy)
        img=native
    local=getattr(opt,"local",None)
    if replay and rec.get("local"):
        check(local is None,"cannot replace frozen local selection")
        local=local_grade.restore(opt.recipe,rec["local"])
    if local is not None:
        if excluded is not None:
            for grid,_ in local_grade.entries(local):
                grid[excluded]=0
        report["local"]=local_grade.freeze(folder,result,local,maps[1],working_profile=working)
    if points:
        if working=="sRGB":
            face_before=img[roi]
        face_sheet(folder,[face_before,previous,preview(result[roi],working,legacy)]+([target_crop] if refit else []))
        evidence.append("face.png")
    report.update(detail_pixels=changed,crop=box,detail_mode=mode)
    profile=dict(engine=VERSION,base=base_params,parameters=params,approved_by_user=False)
    write_json(folder/"profile.json",profile)
    recipe=dict(source=source,profile=profile,base=base_params,mode=report["mode"],landmarks=points,
                maps=save_maps(folder,maps),layers=layers,crop=box)
    if local is not None:
        recipe["local"]=report["local"]
    if result.dtype==np.uint16:
        work.record(recipe,working,legacy)
    recipe["digest"]=digest(recipe)
    write_json(folder/"recipe.json",recipe)
    report["before"]=shared["before"] if shared else checks(img)
    report["after"]=checks(result)
    guards=[] if safe_clip(report["before"],report["after"]) else ["clipping"]
    src,dst=samples(img,maps),samples(result,maps)
    report["metrics"]={}
    for k,zone in (("face_skin","face"),("body_skin","body")):
        if k not in src:
            if report["base_pixels"][zone]:
                guards.append(k+".insufficient_samples")
            continue
        old=features(srgb_samples(src[k][0],working,legacy))
        stat=measure(features(srgb_samples(dst[k][0],working,legacy)),old,{"L50":[old["L50"],1]},True)
        stat.pop("loss")
        report["metrics"][k]=stat
        guards.extend(k+"."+g for g in stat["guards"])
    report["guards_failed"]=guards
    status=report["status"]="rejected" if guards else "pending_review"
    if working=="sRGB":
        before=display(overview(img))
    view=preview(result,working,legacy)
    save_comparison(folder,[("Original",before),("M1.4",display(overview(view)))])
    report["full_written"]=bool(opt.full and not guards)
    if report["full_written"]:
        if result.dtype==np.uint16:
            write_master(folder,result,work.profile(working))
        Image.fromarray(view).save(folder/"retouched.png",compress_level=3,icc_profile=ICC)
    report["performance"]=dict(base_reused=bool(shared),base_s=round(base_ready-start,3),
                               detail_and_checks_s=round(time.perf_counter()-base_ready,3))
    report["seconds"]=round(time.perf_counter()-start,2)
    write_json(folder/"report.json",report)
    notebook(folder,report,[
        ("brief","ok","单人厚涂实验，未写入个人偏好。",["report.json"]),
        ("masks","ok","语义网格和原生面部局部蒙版。",["labels.png","weight.png"]+[k+".png" for k in layers]+(["protection.png"] if excluded is not None else [])),
        ("tone","ok","局部选区与参数见配方。" if local else "参数及配对校准记录。",["profile.json"]+(["trials.json"] if refit else [])+(local_grade.filenames(local)+["recipe.json"] if local else [])),
        ("skin","ok","面部细节模式 "+mode,["report.json"]),
        ("balance","ok","检查肤色与剪切。",["report.json"]),
        ("review",status,"面部从左到右为原片、M1.3、M1.4，校准时最右为手工版。",evidence),
        ("finish",status,"保存本图实际参数与选区。",["recipe.json"]+(["retouched.png"] if report["full_written"] else []))])
    return {k:report[k] for k in ("status","detail_mode","detail_pixels","warnings","guards_failed","seconds","full_written")}


def main(opt):
    if opt.command=="registry":
        return dict(ok=True,engine=VERSION,axes={k:[0,100,1] for k in AXES},defaults=DEFAULT)
    if getattr(opt,"job",None) is not None:
        opt.out = retouch_job.step(opt.job, "pearl-" + opt.command) / "result"
    check(not opt.out.exists(),"output already exists")
    opt.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=opt.out.parent) as tmp:
        dest=Path(tmp)/"publish"
        dest.mkdir()
        result=run(opt,dest)
        dest.rename(opt.out)
    return dict(ok=True,out=str(opt.out),**result)


if __name__=="__main__":
    try:
        print(json.dumps(main(parse()),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),type=type(exc).__name__)))
        sys.exit(1)
