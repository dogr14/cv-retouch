"""Local M1.2 style extraction, fitting, application and frozen replay."""
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

from PIL import Image
from retouch import Parser, display, load, metadata, write_json
from studio import read, overview, ICC
from style import notebook, save_comparison, checks
from style_core import digest, safe_clip
from style_m11 import segment, save_maps, restore_maps
from region_grade import samples, adapt, check, np, SKIN, axes, measure, features
from style_curves import (AXES, VERSION, extract, consensus, fit, render, validate,
                          ambient_samples)

STYLE = "changzhao.signature/1"


def parse():
    parser = Parser(description=__doc__)
    subs = parser.add_subparsers(dest="command",required=True)
    subs.add_parser("registry")
    for command in ("extract","fit","apply","replay"):
        sub = subs.add_parser(command)
        sub.add_argument("--out",type=Path,required=True)
        if command!="replay":
            sub.add_argument("--gpu",default="RTX 2060")
        if command!="extract":
            sub.add_argument("--input",type=Path,required=True)
            sub.add_argument("--full",action="store_true")
        if command in ("extract","fit"):
            group = sub.add_mutually_exclusive_group(required=True)
            group.add_argument("--reference",type=Path,nargs="+")
            if command=="fit":
                group.add_argument("--style",type=Path)
                sub.add_argument("--seed-profile",type=Path,help="center the non-skin search on this preset")
                sub.add_argument("--radius",type=int,help="maximum absolute deviation per ambient axis")
        elif command=="apply":
            sub.add_argument("--profile",type=Path,required=True)
            sub.add_argument("--edits",type=Path,help="absolute ambient control overrides")
            sub.add_argument("--adapt",action="store_true",help="attenuate unsafe skin settings")
        else:
            sub.add_argument("--recipe",type=Path,required=True)
    return parser.parse_args()


def build_style(works):
    hashes = [w["source"]["sha256"] for w in works]
    check(len(set(hashes))==len(works),"duplicate reference")
    pooled = consensus([w["features"] for w in works])
    check("ambient" in pooled,"no majority non-skin evidence")
    uncertain = [k for k,s in pooled["ambient"]["iqr"].items()
                 if k!="n" and s>(12 if k.startswith("L") or k=="C50" else 9)]
    return dict(schema=STYLE,engine=VERSION,works=works,pooled=pooled,
                high_spread=uncertain,approved_by_user=False)


def style_for(opt):
    if getattr(opt,"style",None):
        saved = read(opt.style)
        check(saved==build_style(saved["works"]),"invalid or inconsistent style")
        return saved
    works = []
    for path in opt.reference:
        source,_ = metadata(path)
        image = load(path,False)
        maps,info = segment(image,opt.gpu,False)
        works.append(dict(source=source,features=extract(samples(image,maps)),inference=info))
        del image
    return build_style(works)


def apply_edits(profile,edits):
    validate(profile)
    check(isinstance(edits,dict) and edits.keys()<=AXES.keys(),"unknown ambient control")
    changed = {**profile,"ambient":{**profile["ambient"],**edits},"approved_by_user":False}
    validate(changed)
    return changed


def operation(opt,folder):
    start = time.perf_counter()
    if opt.command in ("extract","fit"):
        style = style_for(opt)
        write_json(folder/"style.json",style)
        if opt.command=="extract":
            return dict(references=len(style["works"]),high_spread=style["high_spread"])
    source,info = metadata(opt.input)
    image = load(opt.input,False)
    report = dict(session_id=uuid.uuid4().hex,command=opt.command,engine=VERSION,source=source,
                  input_info=info,revision=1,warnings=[])
    warnings = report["warnings"]
    if opt.command=="replay":
        recipe = read(opt.recipe)
        check(source==recipe["source"],"recipe input mismatch")
        profile = recipe["profile"]
        validate(profile)
        check(digest(profile)==recipe["profile_digest"],"profile mismatch")
        maps = restore_maps(opt.recipe,recipe["maps"])
        report["inference"] = dict(mode="replay",face_guard=recipe["guard"])
    else:
        maps,report["inference"] = segment(image,opt.gpu,True)
    guard = report["inference"]["face_guard"]
    if guard=="face_locked":
        warnings.append("face locked after landmark check")
    src = samples(image,maps)
    check(ambient_samples(src) is not None,"insufficient non-skin samples")
    if opt.command=="fit":
        seed = read(opt.seed_profile) if getattr(opt,"seed_profile",None) else None
        radius = getattr(opt,"radius",None)
        if seed is not None:
            report["seed_digest"] = digest(seed)
            radius = 4 if radius is None else radius
        profile,report["fitting"],trials = fit(src,style["pooled"],seed,radius)
        profile["style_digest"] = digest(style)
        report["references"] = [w["source"]["sha256"] for w in style["works"]]
        if style["high_spread"]:
            warnings.append("weak consensus: "+", ".join(style["high_spread"]))
        for k in sorted(SKIN):
            if k not in profile["skin"]:
                warnings.append(k+": missing source or majority evidence")
            else:
                warnings.extend(k+": "+w for w in report["fitting"][k]["warnings"])
        report["evaluations"] = sum(map(len,trials.values()))
        write_json(folder/"fit-trials.json",trials)
    elif opt.command=="apply":
        profile = apply_edits(read(opt.profile),read(opt.edits) if opt.edits else {})
        if opt.adapt:
            report["adaptation"] = {}
            report["requested_profile_digest"] = digest(profile)
            for k in sorted(profile["skin"].keys() & src.keys()):
                values,attempts = adapt(k,src[k],profile["skin"][k])
                report["adaptation"][k] = attempts
                if values!=profile["skin"][k]:
                    warnings.append(k+": attenuated for this image")
                    profile["skin"][k] = values
    validate(profile)
    active = {k:p for k,p in profile["skin"].items() if k in src}
    for k in sorted(profile["skin"].keys()-active.keys()):
        warnings.append(k+": skipped on this image")
    effective = {**profile,"skin":active}
    if opt.command=="replay":
        check(profile==effective,"recipe region mismatch")
    write_json(folder/"profile.json",profile)
    write_json(folder/"recipe.json",dict(source=source,profile=effective,
               profile_digest=digest(effective),maps=save_maps(folder,maps),guard=guard))
    result = render(image,maps,effective)
    if image.shape[2]==4:
        check(np.array_equal(image[:,:,3],result[:,:,3]),"alpha mismatch")
    report["alpha"] = "unchanged" if image.shape[2]==4 else "absent"
    dst = samples(result,maps)
    report["before"],report["after"] = checks(image),checks(result)
    guards = [] if safe_clip(report["before"],report["after"]) else ["global.clipping"]
    report["metrics"] = {}
    for k,(rgb,_) in src.items():
        base = features(rgb)
        stats = measure(features(dst[k][0]),base,{"L50":[base["L50"],1]},k in SKIN)
        stats.pop("loss")
        report["metrics"][k] = stats
        guards.extend(k+"."+reason for reason in stats["guards"])
    report["guards_failed"] = guards
    status = report["status"] = "rejected" if guards else "pending_review"
    thumb = display(overview(result))
    save_comparison(folder,[("Original",display(overview(image))),("M1.2",thumb)])
    thumb.save(folder/"preview.jpg",quality=95,subsampling=0,icc_profile=ICC)
    if opt.full and not guards:
        Image.fromarray(result).save(folder/"retouched.png",compress_level=3,icc_profile=ICC)
    report["full_written"] = (folder/"retouched.png").exists()
    report["seconds"] = round(time.perf_counter()-start,3)
    write_json(folder/"report.json",report)
    steps = [
        ("brief","ok","参考统计不写入个人偏好。",["report.json"]+
            (["style.json"] if opt.command=="fit" else [])),
        ("masks","ok","本图语义标签与保护权重。",["labels.png","weight.png"]),
        ("tone","ok","非皮肤区域应用 RGB 曲线和分离色调。",["profile.json"]+
            (["fit-trials.json"] if opt.command=="fit" else [])),
        ("skin","ok","皮肤独立处理，生效区域为 "+(", ".join(active) or "无"),["report.json"]),
        ("balance","ok","记录本图实际参数与蒙版校验值。",["recipe.json"]),
        ("review",status,"请检查妆容、发丝、肤色及光影。",["compare.jpg","report.json"]),
        ("finish",status,"保留配方与审片记录。",["recipe.json"]+
            (["retouched.png"] if report["full_written"] else []))]
    notebook(folder,report,steps)
    return {k:report[k] for k in ("status","seconds","guards_failed","warnings","full_written")}


def main(opt):
    if opt.command=="registry":
        return dict(ok=True,engine=VERSION,ambient={k:[-v,v,1] for k,v in AXES.items()},
                    skin={k:axes(k) for k in sorted(SKIN)})
    check(not opt.out.exists(),"output already exists")
    opt.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=opt.out.parent) as tmp:
        dest = Path(tmp)/"publish"
        dest.mkdir()
        summary = operation(opt,dest)
        dest.rename(opt.out)
    return dict(ok=True,out=str(opt.out.resolve()),**summary)


if __name__=="__main__":
    try:
        print(json.dumps(main(parse()),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),type=type(exc).__name__)))
        sys.exit(1)
