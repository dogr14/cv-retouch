"""Portable, global-only colour styles. No geometry, source masks or skin edits."""
import hashlib
import json
import math

from retouch_core import check, cv2, grade, np, number
from portrait import CURVES, tone
from retouch import display, load, metadata
from segment_gpu import LABELS

SCHEMA = "changzhao.style/0.2"
VERSION = "m1.0"
# name: (Studio lower/upper bounds, fitting bound, resolution, local radius)
PARAMS = {
    "color.ev": (-3, 3, .6, .025, .15),
    "color.warmth": (-100, 100, 24, 1, 6),
    "color.tint": (-100, 100, 20, 1, 5),
    "color.saturation": (-100, 100, 30, 1, 8),
    "color.contrast": (-100, 100, 25, 1, 6),
    "color.shadows": (-100, 100, 24, 1, 6),
    "color.highlights": (-100, 100, 24, 1, 6),
    "strength": (0, 1, 1, .05, .2),
}
CLIP_LIMIT = .01
MIN_SAMPLES = 32


def digest(obj):
    data = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def flatten(settings):
    check(isinstance(settings, dict) and set(settings) == {"color", "preset", "strength", "frequency", "plan"},
          "expected global Studio settings only")
    check(settings["frequency"] == {} and settings["plan"] == {}, "local edits cannot migrate")
    check(settings["preset"] in CURVES and isinstance(settings["color"], dict), "invalid preset/color")
    values = {"color."+k:v for k,v in settings["color"].items()}
    values["strength"] = settings["strength"]
    check(values.keys() == PARAMS.keys(), "unexpected or missing colour fields")
    for name, val in values.items():
        number(val, *PARAMS[name][:2], name)
    return values


def settings_for(preset, values):
    return dict(preset=preset, strength=values["strength"], plan={}, frequency={},
                color={k[6:]:v for k,v in values.items() if k.startswith("color.")})


def on_grid(x, axis):
    q = (x-axis["min"])/axis["step"]
    return axis["min"] <= x <= axis["max"] and math.isfinite(q) and abs(q-round(q)) < 1e-7


def validate_style(profile, settings):
    check(profile["schema"] == SCHEMA, "unsupported style schema")
    check(isinstance(profile["id"],str) and profile["id"].strip(), "invalid style id")
    check(type(profile["revision"]) is int and profile["revision"] > 0, "invalid revision")
    if "settings_digest" in profile:
        check(digest(settings) == profile["settings_digest"], "settings digest mismatch")
    values = flatten(settings)
    search = profile["search"]
    check(search["mode"] == "absolute" and search["other_parameters"] == "locked",
          "only absolute, locked-by-default profiles supported")
    limit = search["max_trials_including_center"]
    check(type(limit) is int and 1 <= limit <= 100, "invalid trial budget")
    axes = search["axes"]
    check(isinstance(axes,dict) and axes.keys() <= PARAMS.keys(), "unknown search axis")
    for name, axis in axes.items():
        check(set(axis) == {"min","max","step"}, name+": invalid bounds")
        for bound in ("min","max"):
            number(axis[bound], *PARAMS[name][:2], name)
        number(axis["step"], 1e-6, 200, name)
        check(on_grid(values[name],axis) and on_grid(axis["max"],axis),name+": invalid grid or center")
    check(set(profile.get("requires",[])) <= {"no_warp","preserve_alpha","check_highlight_clipping"},
          "unsupported style requirement")


def candidates(profile, settings, patches):
    validate_style(profile, settings)
    search = profile["search"]
    check(isinstance(patches,list) and len(patches)+1 <= search["max_trials_including_center"],
          "invalid candidates or trial budget exceeded")
    results = [("center", {}, settings)]
    for i,patch in enumerate(patches,1):
        check(isinstance(patch,dict) and patch, "non-empty parameter patch required")
        values = flatten(settings)
        for key,value in patch.items():
            check(key in search["axes"],key+": locked")
            number(value,*PARAMS[key][:2],key)
            check(on_grid(value, search["axes"][key]),key+": outside allowed grid")
            values[key] = value
        new = settings_for(settings["preset"],values)
        check(all(new != old for _,_,old in results),"duplicate candidate")
        results.append((f"trial-{i:02d}",patch,new))
    return results


def render(pixels, settings):
    out = pixels.copy()
    grade(out,settings["color"])
    tone(out,settings["preset"],settings["strength"])
    return out


def clipping(rgb):
    return {key:float(np.mean(np.any(rgb == val,axis=-1))) for key,val in (("black",0),("white",65535 if rgb.dtype==np.uint16 else 255))}


def safe_clip(before,after):
    return all(after[k]-before[k] <= CLIP_LIMIT+1e-9 for k in before)


def describe(rgb):
    """RGB data are original pixel samples, never gray-matted preview pixels."""
    lab = cv2.cvtColor(rgb.reshape(-1,1,3).astype(np.float32)/(65535 if rgb.dtype==np.uint16 else 255),cv2.COLOR_RGB2Lab)[:,0]
    light,a,b = lab.T
    p10,p25,p50,p75,p90,p98 = np.percentile(light,[10,25,50,75,90,98])
    result = dict(L10=p10,L50=p50,L90=p90,L98=p98,C50=np.median(np.hypot(a,b)),
                  a50=np.median(a),b50=np.median(b))
    for tag,mask in (("dark",light<=p25),("bright",light>=p75)):
        result[tag+"_a"] = np.median(a[mask])
        result[tag+"_b"] = np.median(b[mask])
    return {k:round(float(v),5) for k,v in result.items()}


def sampled(pixels, gpu=None):
    h,w = pixels.shape[:2]
    stride = max(1,math.ceil(math.sqrt(h*w/32000)))
    view = pixels[stride//2::stride,stride//2::stride]
    if min(view.shape[:2]) == 0:
        view = pixels[::stride,::stride]
    visible = view[:,:,3] == 255 if view.shape[2] == 4 else np.ones(view.shape[:2],bool)
    check(int(visible.sum()) >= MIN_SAMPLES, "insufficient opaque samples")
    masks = {"global":visible}
    provider = None
    if gpu:
        from segment_gpu import predict
        thumb = cv2.resize(pixels,(min(w,1024),min(h,1024)),interpolation=cv2.INTER_AREA)
        labels,provider = predict(np.asarray(display(thumb)),gpu)
        local = cv2.resize(labels,visible.shape[::-1],interpolation=cv2.INTER_NEAREST)
        for i,name in enumerate(LABELS):
            mask = (local == i) & visible
            if mask.sum() >= MIN_SAMPLES:
                masks[name] = mask
    sampled_rgb = view[:,:,:3].copy()
    features = {k:dict(count=int(m.sum()),lab=describe(sampled_rgb[m]),
                       clipping=clipping(sampled_rgb[m])) for k,m in masks.items()}
    return dict(stride=stride,regions=features,inference=provider),sampled_rgb,masks


def analyze(path, gpu=None):
    source,info = metadata(path)
    pixels = load(path,False)
    report,rgb,masks = sampled(pixels,gpu)
    report.update(source=source,input_info=info,engine=VERSION)
    return report,rgb,masks


def target_regions(source, reference, selected):
    if selected:
        check(all(k in source and k in reference for k in selected),"missing requested region")
        keys = list(dict.fromkeys(selected))
    else:
        keys = ["global"]
    return {k:reference[k]["lab"] for k in keys}


def region_loss(image,masks,targets):
    errors = []
    for region,goal in targets.items():
        feat = describe(image[masks[region]])
        # Do not match another person's skin chromaticity.
        terms = [(feat[k]-v)/(4 if k.startswith("L") else 3) for k,v in goal.items()
                 if not region.endswith("_skin") or k.startswith("L")]
        errors.append(float(np.mean(np.abs(terms))))
    return sum(errors)/len(errors)


def paired_check(source,reference):
    a,x,m = source
    b,y,n = reference
    check(all(a["source"][k] == b["source"][k] for k in ("width","height")),
          "paired target dimensions differ")
    check(np.array_equal(m["global"],n["global"]), "paired coverage mismatch")
    gray = [cv2.cvtColor(im,cv2.COLOR_RGB2GRAY)[m["global"]] for im in (x,y)]
    check(min(float(t.std()) for t in gray)>2 and np.corrcoef(*gray)[0,1] >= .90,
          "paired target structure mismatch or insufficient variation")


def fit(source, reference, paired=False, regions=None):
    """Deterministic bounded coordinate fit. Never accesses a reference recipe."""
    a,x,masks = source
    b,y,_ = reference
    if paired:
        paired_check(source,reference)
    target = target_regions(a["regions"],b["regions"],regions)
    mask = masks["global"]
    before = a["regions"]["global"]["clipping"]
    log,seen = [],set()
    best = None

    def evaluate(preset,values):
        nonlocal best
        key = (preset,tuple(values.items()))
        if key in seen:
            return
        seen.add(key)
        settings = settings_for(preset,values)
        rendered = render(x,settings)
        clip = clipping(rendered[mask])
        ok = safe_clip(before,clip)
        if paired:
            errors = cv2.absdiff(rendered,y)
            loss = float(np.mean([errors[masks[k]].mean() for k in target]))
        else:
            loss = region_loss(rendered,masks,target)
        item = dict(id=len(log),preset=preset,values=values,loss=loss,clipping=clip,
                    status="eligible" if ok else "rejected_clipping")
        log.append(item)
        if ok and (best is None or loss < best["loss"]-1e-9):
            best = item

    zero = dict.fromkeys(PARAMS,0)
    evaluate("neutral",zero)
    for preset in ("clear","warm"):
        for i in range(1,11):
            evaluate(preset,dict(zero,strength=i/10))
    for multiplier in (4,2,1,1):
        if best["loss"] == 0:
            break
        for name,(_,_,bound,step,_) in PARAMS.items():
            base = best["values"]
            if name == "strength" and best["preset"] == "neutral":
                continue
            for d in (-2,-1,1,2):
                trial = base.copy()
                trial[name] = round(np.clip(base[name]+step*d*multiplier,
                                            0 if name=="strength" else -bound,bound).item(),6)
                evaluate(best["preset"],trial)
        for preset in ("clear","warm"):
            base = best["values"]
            for v in (0,.25,.5,.75,1):
                evaluate(preset,dict(base,strength=v))
    settings = settings_for(best["preset"],best["values"])
    return settings,log,best["id"]


def make_profile(label,settings,reference,metrics):
    axes = {}
    for key,x in flatten(settings).items():
        lo,hi,_,step,radius = PARAMS[key]
        if key == "strength" and settings["preset"] == "neutral":
            continue
        axes[key] = {"min":max(lo,round(x-radius,6)), "max":min(hi,round(x+radius,6)), "step":step}
    profile = dict(schema=SCHEMA,id=label,revision=1,status="provisional",label=label,
                   engine=VERSION,settings_digest=digest(settings),references=[reference],
                   direct_settings="direct.settings.json",approved_by_user=False,
                   requires=["preserve_alpha","no_warp","check_highlight_clipping"],
                   preference_scope="session",fitted_metrics=metrics,
                   search=dict(mode="absolute",other_parameters="locked",
                               max_trials_including_center=12,axes=axes,bounds_origin="engineering_prior"))
    validate_style(profile,settings)
    return profile
