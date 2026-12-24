"""M1 local style CLI. All successful jobs publish to a new directory."""
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid
import cv2

from PIL import Image, ImageDraw, ImageOps
from retouch import (DEFAULT, Parser, check, display, load, metadata, np,
                     validate, write_json)
from studio import ICC, ROOT, export_recipe, overview, read
from style_core import (PARAMS, VERSION, analyze, candidates, digest, fit,
                        make_profile, render, safe_clip, sampled)


def parse():
    parser = Parser(description=__doc__)
    subs = parser.add_subparsers(dest="command",required=True)
    subs.add_parser("registry")
    for command in ("analyze","fit","apply"):
        sub = subs.add_parser(command)
        sub.add_argument("--input",type=Path,required=True)
        sub.add_argument("--out",type=Path,required=True)
        if command in ("fit","analyze"):
            sub.add_argument("--semantic",action="store_true")
            sub.add_argument("--gpu",default="RTX 2060")
        if command == "fit":
            sub.add_argument("--reference",type=Path,required=True)
            sub.add_argument("--paired",action="store_true",help="Only for same, registered source")
            sub.add_argument("--controlled",action="store_true",help="Mark synthetic test target")
            sub.add_argument("--regions",nargs="+")
            sub.add_argument("--name",required=True)
        if command == "apply":
            sub.add_argument("--profile",type=Path,required=True)
            sub.add_argument("--trials",type=Path,help="JSON with candidates: list of absolute patches")
            sub.add_argument("--full",action="store_true",help="Write full-size PNGs as well")
    return parser.parse_args()


def notebook(folder,report,steps):
    template = read(ROOT/"docs/portrait-agent-v01/retouch-session.ipynb")
    meta = template["metadata"]["changzhao"]
    meta.update(template=False,session_id=report["session_id"],status=report["status"],
                source_sha256=report["source"]["sha256"],engine_version=report.get("engine",VERSION),
                target_revision=report["revision"],branch="main",head_revision="original",
                resume_from="review",last_event_id=len(steps))
    template["cells"][0]["source"] = [
        "# "+("M1" if report.get("engine",VERSION)==VERSION else report["engine"])+" · "+report["command"]+"\n\n",report["status"]+" · "+report["session_id"]+"\n\n",
        "未记录用户选择。详见 [report.json](report.json) 和 [events.jsonl](events.jsonl)。"]
    with (folder/"events.jsonl").open("w",encoding="utf-8") as stream:
        for i,(step,status,reason,refs) in enumerate(steps,1):
            cell = template["cells"][i]
            data = cell["metadata"]["changzhao"]
            check(data["step"]==step,"notebook template changed")
            event = dict(event_id=i,actor="local",step=step,status=status,reason=reason,evidence=refs)
            stream.write(json.dumps(event,ensure_ascii=False,allow_nan=False)+"\n")
            data.update(status=status,reason=reason,evidence=refs,attempts=[i])
            cell["source"] = [cell["source"][0],"\n**"+status+"**　"+reason+"\n\n",
                              " · ".join(f"[{p}]({p})" for p in refs)]
            if step=="tone":
                for item in report.get("trials",[]):
                    cell["source"].append("\n\n"+item["id"]+" · "+item["status"]+
                                          " · "+json.dumps(item["set"]))
            if step=="review" and (folder/"compare.jpg").exists():
                cell["source"].append("\n\n![compare](compare.jpg)")
    write_json(folder/"retouch.ipynb",template)


def fit_style(opt,folder,report):
    check(opt.semantic or not opt.regions or set(opt.regions)=={"global"},
          "region fitting needs --semantic")
    gpu = opt.gpu if opt.semantic else None
    source = analyze(opt.input,gpu)
    target = analyze(opt.reference,gpu)
    settings,log,winner = fit(source,target,opt.paired,opt.regions)
    metrics = dict(mode="paired_rgb_mae" if opt.paired else "distribution_lab_distance",
                   controlled=opt.controlled,regions=opt.regions or ["global"],
                   baseline=log[0]["loss"],fitted=log[winner]["loss"],winner=winner,
                   evaluated=len(log))
    profile = make_profile(opt.name,settings,target[0]["source"]["sha256"],metrics)
    write_json(folder/"source.json",source[0])
    write_json(folder/"reference.json",target[0])
    write_json(folder/"direct.settings.json",settings)
    write_json(folder/"style.profile.json",profile)
    write_json(folder/"fit-trials.json",log)
    report.update(source=source[0]["source"],revision=1,status="provisional",
                  metrics=metrics,profile_digest=digest(profile))
    return (["source.json","reference.json"],["fit-trials.json","direct.settings.json"],
            ["style.profile.json"],"采样拟合，未确认偏好。"+json.dumps(metrics))


def checks(pixels):
    """Native visible area counts, bounded auxiliary memory."""
    visible = dark = bright = 0
    for row in range(0,len(pixels),256):
        block = pixels[row:row+256]
        channels=cv2.split(block)
        r,g,b=channels[:3]
        low=cv2.min(cv2.min(r,g),b)==0
        high=cv2.max(cv2.max(r,g),b)==(65535 if block.dtype==np.uint16 else 255)
        if len(channels)==4:
            mask=channels[3]>0
            low &= mask
            high &= mask
            visible+=int(np.count_nonzero(mask))
        else:
            visible+=low.size
        dark+=int(np.count_nonzero(low))
        bright+=int(np.count_nonzero(high))
    check(visible>0,"empty image")
    return dict(black=dark/visible,white=bright/visible)


def save_comparison(folder,cards):
    cols = min(3,len(cards))
    sheet = Image.new("RGB",(cols*400,510*((len(cards)+cols-1)//cols)),(232,233,236))
    draw = ImageDraw.Draw(sheet)
    for i,(label,image) in enumerate(cards):
        x,y = (i%cols)*400,(i//cols)*510
        tile = ImageOps.contain(image,(394,478))
        draw.text((x+8,y+5),label,fill="#222222")
        sheet.paste(tile,(x+(400-tile.width)//2,y+26+(478-tile.height)//2))
    sheet.save(folder/"compare.jpg",quality=94,subsampling=0,icc_profile=ICC)


def apply_style(opt,folder,report):
    profile = read(opt.profile)
    check(profile["direct_settings"]=="direct.settings.json","invalid settings path")
    settings = read(opt.profile.with_name("direct.settings.json"))
    patches = []
    if opt.trials:
        proposal = read(opt.trials)
        check(set(proposal)=={"candidates"}, "expected only candidates in trial file")
        patches = proposal["candidates"]
    jobs = candidates(profile,settings,patches)
    source,info = metadata(opt.input)
    original = load(opt.input,False)
    before = checks(original)
    cards = [("original",display(overview(original)))]
    report.update(source=source,input_info=info,revision=profile["revision"],profile_digest=digest(profile),
                  before=before,baseline=sampled(original)[0],trials=[],
                  status="full_written_pending_review" if opt.full else "preview_ready")
    write_json(folder/"style.profile.json",profile)
    write_json(folder/"direct.settings.json",settings)
    for name,patch,config in jobs:
        start = time.perf_counter()
        dest = folder/name
        dest.mkdir()
        recipe = read(DEFAULT)
        recipe.update(source=source,color=config["color"])
        validate(recipe,source)
        pixels = render(original,config)
        check(pixels.shape == original.shape,"unexpected size change")
        if pixels.shape[2]==4:
            check(np.array_equal(pixels[:,:,3],original[:,:,3]),"alpha changed")
        after = checks(pixels)
        status = "pending_review" if safe_clip(before,after) else "rejected_clipping"
        thumb = display(overview(pixels))
        thumb.save(dest/"preview.jpg",quality=95,subsampling=0,icc_profile=ICC)
        cards.append((name+("  CLIP" if status=="rejected_clipping" else ""),thumb))
        export_recipe(dest,recipe,config,[])
        if opt.full:
            Image.fromarray(pixels).save(dest/"retouched.png",compress_level=3,icc_profile=ICC)
        item = dict(id=name,parent="original",set=patch,status=status,settings=config,
                    recipe=name+"/recipe.json",clipping=after,features=sampled(pixels)[0],
                    alpha="unchanged" if pixels.shape[2]==4 else "absent",
                    seconds=round(time.perf_counter()-start,3))
        report["trials"].append(item)
        del pixels
    save_comparison(folder,cards)
    return (["report.json"],[t["recipe"] for t in report["trials"]],
            ["compare.jpg","style.profile.json"],"每个候选从同一原片独立渲染，参数以固定值为基准。")


def execute(opt,folder):
    start = time.perf_counter()
    report = dict(session_id=uuid.uuid4().hex,command=opt.command,engine=VERSION)
    if opt.command=="analyze":
        data = analyze(opt.input,opt.gpu if opt.semantic else None)[0]
        write_json(folder/"analysis.json",data)
        return dict(regions=list(data["regions"]),color=data["input_info"]["color"])
    analyze_refs,tone_refs,final_refs,note = (fit_style if opt.command=="fit" else apply_style)(opt,folder,report)
    report["seconds"] = round(time.perf_counter()-start,3)
    write_json(folder/"report.json",report)
    steps = [
        ("brief","ok","原片哈希与本轮任务已登记。",["report.json"]),
        ("masks","ok","只用有效像素统计，未迁移局部选区。",analyze_refs),
        ("tone","ok",note,tone_refs),
        ("skin","skipped","M1 未启用肤质处理。",[]),
        ("balance","skipped","M1 未启用局部编辑。",[]),
        ("review","pending","尚需目视检查，未自动选片。",final_refs),
        ("finish",report["status"],"已记录当前版本，未更新长期偏好。",final_refs)]
    notebook(folder,report,steps)
    summary = dict(status=report["status"],seconds=report["seconds"])
    if "metrics" in report:
        summary.update(report["metrics"])
    else:
        summary["trials"] = {t["id"]:t["status"] for t in report["trials"]}
    return summary


def main(opt):
    if opt.command=="registry":
        names = ("min","max","fit_abs_max","step","radius")
        return dict(ok=True,engine=VERSION,parameters={k:dict(zip(names,v)) for k,v in PARAMS.items()})
    check(not opt.out.exists(),"output already exists")
    opt.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=opt.out.parent) as scratch:
        folder = Path(scratch)/"publish"
        folder.mkdir()
        result = execute(opt,folder)
        folder.rename(opt.out)
    return dict(ok=True,out=str(opt.out.resolve()),**result)


if __name__=="__main__":
    try:
        print(json.dumps(main(parse()),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),type=type(exc).__name__)))
        sys.exit(1)
