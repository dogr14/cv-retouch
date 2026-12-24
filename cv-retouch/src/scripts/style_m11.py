"""Local M1.1 semantic grading. Fit, apply on another image, or replay offline."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

from PIL import Image
from retouch import Parser, display, load, metadata, write_json
from studio import read, overview, ICC
from segment_gpu import predict, LABELS
from parts_gpu import locate
from style import notebook, save_comparison, checks
from style_core import digest, flatten, render as global_render, safe_clip
from region_grade import (VERSION, adapt, axes, check, cv2, features, masks, measure, np,
                          optimize, render, samples, validate_params, SKIN)

SCHEMA = "changzhao.regions/1"


def parse():
    parser = Parser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("registry")
    for command in ("fit","apply","replay"):
        sub = subs.add_parser(command)
        sub.add_argument("--input", type=Path, required=True)
        sub.add_argument("--out", type=Path, required=True)
        sub.add_argument("--full", action="store_true")
        if command != "replay":
            sub.add_argument("--gpu", default="RTX 2060")
        if command == "fit":
            sub.add_argument("--reference", type=Path, required=True)
            sub.add_argument("--regions", nargs="+", choices=LABELS,
                             default=["face_skin","body_skin","hair","clothes"])
            sub.add_argument("--baseline", type=Path, help="M1 direct.settings.json")
            sub.add_argument("--name",default="regional")
        elif command == "apply":
            sub.add_argument("--profile", type=Path, required=True)
            sub.add_argument("--edits", type=Path, help="absolute per-region patches")
            sub.add_argument("--adapt", action="store_true", help="attenuate only failing zones")
        else:
            sub.add_argument("--recipe", type=Path, required=True)
    return parser.parse_args()


def segment(image,gpu,protect):
    # Use the same preprocessing as the M1 MediaPipe path.
    h,w = image.shape[:2]
    small = cv2.resize(image,(min(w,1024),min(h,1024)),interpolation=cv2.INTER_AREA)
    labels,run = predict(np.asarray(display(small)),gpu)
    info = {"human":run,"face_guard":"off"}
    points = None
    if protect:
        thumb = overview(image)
        alpha = thumb[:,:,3] if thumb.shape[2]==4 else None
        xy,confidence,info["pose"] = locate(np.asarray(display(thumb)),alpha,gpu)
        score = float(np.median(confidence[23:91]))
        info["landmark_score"] = score
        face = xy[23:91]/(np.array(thumb.shape[1::-1])-1)
        center = np.rint(np.clip(face[30],0,1)*255).astype(int)
        cx,cy = center
        patch = labels[max(0,cy-4):cy+5,max(0,cx-4):cx+5]
        if score>=.20 and np.isfinite(face).all() and np.any(patch==LABELS.index("face_skin")):
            points = np.clip(face,0,1)
            info["face_guard"]="landmarks"
        else:
            info["face_guard"]="face_locked"
    ids,weight = masks(labels,points)
    if info["face_guard"]=="face_locked":
        weight[ids==LABELS.index("face_skin")]=0
    return (ids,weight),info


def save_maps(folder,maps):
    result = {}
    for name,array in zip(("labels.png","weight.png"),maps):
        path = folder/name
        Image.fromarray(array).save(path)
        result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def restore_maps(path,hashes):
    result = []
    for name in ("labels.png","weight.png"):
        file = path.parent/name
        check(hashlib.sha256(file.read_bytes()).hexdigest()==hashes[name],name+": checksum mismatch")
        with Image.open(file) as im:
            check(im.mode=="L" and im.size==(1024,1024),"invalid mask")
            result.append(np.array(im))
    check(result[0].max()<len(LABELS),"invalid label index")
    return tuple(result)


def validate_profile(profile):
    check(profile["schema"]==SCHEMA and profile["engine"]==VERSION,"unsupported regional profile")
    validate_params(profile["regions"])
    check(profile["regions"],"no active regions")


def update_profile(profile,patch):
    validate_profile(profile)
    check(isinstance(patch,dict) and patch.keys()<=profile["regions"].keys(),"region not enabled")
    values = {}
    for name,base in profile["regions"].items():
        delta = patch.get(name,{})
        check(isinstance(delta,dict),"expected regional patch")
        values[name]={**base,**delta}
    validate_params(values)
    return {**profile,"regions":values}


def fit(opt,src,folder,report):
    metadata_ref,info = metadata(opt.reference)
    ref_image = load(opt.reference,False)
    ref_maps,run = segment(ref_image,opt.gpu,False)
    ref = samples(ref_image,ref_maps)
    del ref_image
    report["reference"] = dict(source=metadata_ref,input_info=info,inference=run)
    params,regions,trial_log = {},{},{}
    for name in dict.fromkeys(opt.regions):
        if name not in src or name not in ref:
            report["warnings"].append(name+": missing or insufficient samples, skipped")
            continue
        params[name],regions[name],trial_log[name] = optimize(name,src[name],ref[name])
        report["warnings"].extend(name+": "+reason for reason in regions[name]["warnings"])
    check(params,"no common usable regions")
    report["fitting"] = regions
    report["evaluations"] = sum(len(rows) for rows in trial_log.values())
    write_json(folder/"fit-trials.json",trial_log)
    return dict(schema=SCHEMA,engine=VERSION,name=opt.name,reference_sha256=metadata_ref["sha256"],
                regions=params,approved_by_user=False)


def metrics(src,dst,report,baseline):
    result = {}
    for name,(rgb,_) in src.items():
        before = features(rgb)
        goal = report.get("fitting",{}).get(name,{}).get("goal",{"L50":[before["L50"],1]})
        def score(pixels):
            feat = features(pixels)
            data = measure(feat,before,goal,name in SKIN)
            if name not in report.get("fitting",{}):
                data.pop("loss")
            return {**data,"L50":feat["L50"],"C50":feat["C50"]}
        result[name] = dict(source=score(rgb),regional=score(dst[name][0]))
        if baseline is not None:
            result[name]["m1"] = score(global_render(rgb[:,None,:],baseline)[:,0])
    return result


def operation(opt,folder):
    start = time.perf_counter()
    source,info = metadata(opt.input)
    image = load(opt.input,False)
    report = dict(session_id=uuid.uuid4().hex,command=opt.command,engine=VERSION,source=source,
                  input_info=info,revision=1,warnings=[])
    if opt.command=="replay":
        recipe = read(opt.recipe)
        check(recipe["source"]==source,"recipe input mismatch")
        profile = recipe["profile"]
        validate_profile(profile)
        check(digest(profile)==recipe["profile_digest"],"profile mismatch")
        maps = restore_maps(opt.recipe,recipe["maps"])
        report["inference"] = dict(mode="replay",original=recipe["guard"])
    else:
        if opt.command=="apply":
            profile = update_profile(read(opt.profile),read(opt.edits) if opt.edits else {})
        maps,report["inference"] = segment(image,opt.gpu,True)
        if report["inference"]["face_guard"]=="face_locked":
            report["warnings"].append("face landmark check failed, face region locked")
    src = samples(image,maps)
    if opt.command=="fit":
        profile = fit(opt,src,folder,report)
    validate_profile(profile)
    active = {k:v for k,v in profile["regions"].items() if k in src}
    for name in profile["regions"].keys()-active.keys():
        report["warnings"].append(name+": insufficient pixels on this image, skipped")
    check(active,"no usable region in source")
    if opt.command=="apply" and getattr(opt,"adapt",False):
        report["adaptation"] = {}
        report["requested_profile_digest"] = digest(profile)
        for name,requested in active.items():
            chosen,attempts = adapt(name,src[name],requested)
            report["adaptation"][name] = attempts
            if chosen != requested:
                active[name] = chosen
                report["warnings"].append(name+": attenuated for this source")
        profile = {**profile,"regions":{**profile["regions"],**active},"approved_by_user":False}
    if opt.command=="replay":
        check(sorted(active)==recipe["applied"],"active region mismatch")
    baseline = None
    if opt.command=="fit" and opt.baseline:
        baseline = read(opt.baseline)
        flatten(baseline)
        report["m1_settings"] = baseline
    write_json(folder/"profile.json",profile)
    map_hashes = save_maps(folder,maps)
    recipe_out = dict(source=source,profile=profile,profile_digest=digest(profile),maps=map_hashes,
                      applied=sorted(active),guard=report["inference"].get("face_guard",
                      report["inference"].get("original")))
    write_json(folder/"recipe.json",recipe_out)
    result = render(image,maps,active)
    check(image.shape==result.shape,"unexpected geometry change")
    if image.shape[2]==4:
        check(np.array_equal(image[:,:,3],result[:,:,3]),"alpha mismatch")
    report["alpha"]="unchanged" if image.shape[2]==4 else "absent"
    report["before"],report["after"] = checks(image),checks(result)
    report["metrics"] = metrics(src,samples(result,maps),report,baseline)
    guards = [k+"."+g for k,v in report["metrics"].items() for g in v["regional"]["guards"]]
    if not safe_clip(report["before"],report["after"]):
        guards.append("global.clipping")
    report["guards_failed"] = guards
    report["status"] = "rejected" if guards else "pending_review"
    cards = [("Original",display(overview(image)))]
    if baseline is not None:
        cards.append(("M1",display(overview(global_render(image,baseline)))))
    thumb = display(overview(result))
    cards.append(("M1.1",thumb))
    save_comparison(folder,cards)
    thumb.save(folder/"preview.jpg",quality=95,subsampling=0,icc_profile=ICC)
    if opt.full and not guards:
        Image.fromarray(result).save(folder/"retouched.png",compress_level=3,icc_profile=ICC)
    report["full_written"] = (folder/"retouched.png").exists()
    report["seconds"]=round(time.perf_counter()-start,3)
    write_json(folder/"report.json",report)
    steps = [
        ("brief","ok","单图记录，未更新长期偏好。",["report.json"]),
        ("masks","ok","语义标签与实际生效的羽化权重。",["labels.png","weight.png"]),
        ("tone","ok","分区调色，未施加全图曲线。",["profile.json"]+
         (["fit-trials.json"] if opt.command=="fit" else [])),
        ("skin","ok","皮肤限制色相和亮度漂移，未磨皮。",["report.json"]),
        ("balance","ok","生效区域 "+" / ".join(sorted(active)),["recipe.json"]),
        ("review",report["status"],"统计检查与目视审片分开。",["compare.jpg"]),
        ("finish",report["status"],"已保存本图配方与可迁移参数。",["recipe.json"]+
         (["retouched.png"] if report["full_written"] else []))]
    notebook(folder,report,steps)
    return {k:report[k] for k in ("status","seconds","guards_failed","warnings","full_written")}


def main(opt):
    if opt.command=="registry":
        return dict(ok=True,engine=VERSION,axes={n:axes(n) for n in LABELS})
    check(not opt.out.exists(),"output already exists")
    opt.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=opt.out.parent) as tmp:
        dest = Path(tmp)/"publish"
        dest.mkdir()
        summary=operation(opt,dest)
        dest.rename(opt.out)
    return dict(ok=True,out=str(opt.out.resolve()),**summary)


if __name__=="__main__":
    try:
        print(json.dumps(main(parse()),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),type=type(exc).__name__)))
        sys.exit(1)
