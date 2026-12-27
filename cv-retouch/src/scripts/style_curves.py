"""M1.2. Robust reference statistics and bounded non-skin grading."""
from region_grade import (SKIN, LABELS, check, cv2, np, number, adjust,
                          features, grid_indices, optimize_features, validate_params)
from style_core import describe

VERSION = "m1.2"
SCHEMA = "changzhao.curves/1"
KNOTS = (64,128,192)
AXES = {f"{c}{k}":24 for c in "rgb" for k in KNOTS}
AXES.update(shadow_red=14,shadow_blue=14,light_red=14,light_blue=14,saturation=24)
ZERO = dict.fromkeys(AXES,0)
SKIN_KEYS = ("L10","L50","L90","C50","a50","b50","hue","coherence")
AMBIENT = tuple(k for k in LABELS if k not in SKIN)


def validate(profile):
    check(profile["schema"]==SCHEMA and profile["engine"]==VERSION,"unsupported style profile")
    p = profile["ambient"]
    check(isinstance(p,dict) and p.keys()==AXES.keys(),"invalid curve settings")
    for key,limit in AXES.items():
        number(p[key],-limit,limit,key)
        check(type(p[key]) is int,"integer curve values required")
    validate_params(profile["skin"])
    check(profile["skin"].keys() <= SKIN,"only skin overrides allowed")


def lut(p):
    # +/-24 at knots 64 apart guarantees increasing control points.
    points = (0,*KNOTS,255)
    return np.stack([np.interp(np.arange(256),points,
                    [0,*(k+p[f"{c}{k}"] for k in KNOTS),255]) for c in "rgb"],
                    axis=1).astype(np.float32)


def tone(rgb,weight,p,table=None):
    if not len(rgb) or not any(p.values()):
        return rgb.copy()
    if table is None:
        table = lut(p)
    out = table[rgb,np.arange(3)]
    y = out[:,0]*.2126+out[:,1]*.7152+out[:,2]*.0722
    out += (out-y[:,None])*(p["saturation"]*.01)
    t = y/255
    env = 4*t*(1-t)
    for key,f in (("shadow",env*(1-t)),("light",env*t)):
        r,b = p[key+"_red"],p[key+"_blue"]
        tint = np.array([r,-(.2126*r+.0722*b)/.7152,b],np.float32)
        out += f[:,None]*tint
    # Avoid manufacturing new endpoint clips when increasing chroma.
    np.clip(out,np.minimum(rgb,1),np.maximum(rgb,254),out=out)
    return np.rint(rgb+(out-rgb)*(weight.astype(np.float32)/255)[:,None]).astype(np.uint8)


def render(image,maps,profile,roi=None):
    validate(profile)
    h,w = image.shape[:2]
    left,top,right,bottom = roi or (0,0,w,h)
    check(0<=left<right<=w and 0<=top<bottom<=h,"invalid crop")
    result = image[top:bottom,left:right].copy()
    xs = grid_indices(w,left,right)
    skin_ids = [LABELS.index(k) for k in SKIN]
    table = lut(profile["ambient"])
    for y in range(top,bottom,256):
        block = result[y-top:y-top+256]
        ys = grid_indices(h,y,y+len(block))
        ids,weight = [a[np.ix_(ys,xs)] for a in maps]
        if block.shape[2]==4:
            weight[block[:,:,3]!=255]=0
        rgb = block[:,:,:3]
        mask = (weight>0) & ~np.isin(ids,skin_ids)
        rgb[mask] = tone(rgb[mask],weight[mask],profile["ambient"],table)
        for name,p in profile["skin"].items():
            mask = (weight>0) & (ids==LABELS.index(name))
            rgb[mask] = adjust(rgb[mask],p,weight[mask],True)
    return result


def ambient_samples(parts):
    found = [parts[k] for k in AMBIENT if k in parts]
    if not found:
        return None
    return tuple(np.concatenate(items) for items in zip(*found))


def signature(rgb, *, extended=False):
    stats = describe(rgb)
    # Prefer low-chroma patches to red fabric or foliage as illuminant evidence.
    peak = 65535 if rgb.dtype == np.uint16 else 255
    lab = cv2.cvtColor(rgb.reshape(-1,1,3).astype(np.float32)/peak,cv2.COLOR_RGB2Lab)[:,0]
    light,a,b = lab.T
    chroma = np.hypot(a,b)
    q1,q3 = np.percentile(light,[25,75])
    if extended:
        c90,c98 = np.percentile(chroma,[90,98])
        stats.update(L25=round(float(q1),5),L75=round(float(q3),5),
                     C90=round(float(c90),5),C98=round(float(c98),5))
    for name,mask in (("dark",light<=q1),("bright",light>=q3)):
        neutral = mask & (chroma<=18) & (light>3) & (light<97)
        if neutral.sum()>=max(16,mask.sum()*.08):
            for key,value in (("a",a),("b",b)):
                stats[name+"_"+key] = float(np.median(value[neutral]))
        else:
            for key in ("a","b"):
                stats.pop(name+"_"+key)
    return stats


def extract(parts):
    ambient = ambient_samples(parts)
    result = {}
    if ambient is not None:
        result["ambient"] = dict(n=len(ambient[0]),**signature(ambient[0]))
    for name in sorted(SKIN & parts.keys()):
        feat = features(parts[name][0])
        result[name] = {k:feat[k] for k in ("n",*SKIN_KEYS)}
    return result


def consensus(references):
    """Each unique work has one vote. Missing regions never supply zeroes."""
    check(len(references)>0,"at least one reference required")
    result = {}
    for region in ("ambient",*sorted(SKIN)):
        rows = [r[region] for r in references if region in r]
        if len(rows)*2<=len(references):
            continue
        med,spread,support = {},{},{}
        for key in sorted(set.union(*(set(r) for r in rows))):
            vals = [r[key] for r in rows if key in r]
            if len(vals)*2<=len(references):
                continue
            lo,mid,hi = np.percentile(vals,[25,50,75])
            med[key] = float(mid)
            spread[key] = float(hi-lo)
            support[key] = len(vals)
        result[region] = dict(median=med,iqr=spread,support=support)
    return result


def goals(base,ref):
    result = {}
    for k,v in base.items():
        if k not in ref["median"]:
            continue
        if k.startswith("L"):
            scale,limit,strength = 4,10,.75
        elif k=="C50":
            scale,limit,strength = 4,8,.55
        elif k in ("a50","b50"):
            scale,limit,strength = 5,4,.3
        else:
            scale,limit,strength = 3,7,.8
        confidence = 1/(1+(ref["iqr"][k]/(scale*3))**2)
        delta = np.clip((ref["median"][k]-v)*strength,-limit,limit)
        result[k] = [float(v+confidence*delta),scale]
    return result


def search(source,ref,seed=None,radius=None):
    if seed is None:
        check(radius is None,"radius requires a seed profile")
        start = ZERO
        bounds = {k:[-limit,limit] for k,limit in AXES.items()}
    else:
        validate(seed)
        check(type(radius) is int and 0<=radius<=48,"expected integer radius 0..48")
        start = seed["ambient"]
        bounds = {k:[max(-limit,start[k]-radius),min(limit,start[k]+radius)]
                  for k,limit in AXES.items()}
    rgb,weight = source
    # Limit fitting work without giving the first label preferential coverage.
    index = np.linspace(0,len(rgb)-1,min(12000,len(rgb)),dtype=int)
    rgb,weight = rgb[index],weight[index]
    base = signature(rgb)
    target = goals(base,ref)
    trials,seen = [],set()
    best = None

    def evaluate(p):
        nonlocal best
        key = tuple(p[k] for k in AXES)
        if key in seen or any(not lo<=p[k]<=hi for k,(lo,hi) in bounds.items()):
            return
        seen.add(key)
        values = signature(tone(rgb,weight,p))
        loss = np.mean([abs(values[k]-v)/scale if k in values else 4
                        for k,(v,scale) in target.items()])
        penalty = sum((p[k]/limit)**2 for k,limit in AXES.items())
        # Discourage abrupt per-channel changes in slope.
        for c in "rgb":
            d = [0,*(p[f"{c}{k}"] for k in KNOTS),0]
            penalty += float(np.sum((np.diff(d,2)/20)**2))
        score = float(loss+.006*penalty)
        row = dict(parameters=p,loss=float(loss),score=score)
        trials.append(row)
        if best is None or score<best["score"]-1e-8:
            best = row

    evaluate(start.copy())
    groups = [[f"{c}{k}" for c in "rgb" for k in group]
              for group in (KNOTS,*[(k,) for k in KNOTS])]
    groups += [[k] for k in ("saturation","shadow_red","shadow_blue","light_red","light_blue")]
    groups += [[k] for k in AXES if k[0] in "rgb"]
    steps = (10,5,2,1) if radius is None else sorted({min(s,radius) for s in (10,5,2,1)}-{0},reverse=True)
    for step in steps:
        if best["score"]<1e-8:
            break
        for group in groups:
            current = best["parameters"]
            for sign in (-1,1):
                evaluate({**current,**{k:current[k]+sign*step for k in group}})
    return best["parameters"],dict(source=base,goal=target,bounds=bounds,
                                   initial=trials[0],selected=best),trials


def fit(parts,pooled,seed=None,radius=None):
    ambient = ambient_samples(parts)
    check(ambient is not None and "ambient" in pooled,"insufficient common non-skin samples")
    p,summary,rows = search(ambient,pooled["ambient"],seed,radius)
    reports,logs,skin = {"ambient":summary},{"ambient":rows},{}
    for name in sorted(SKIN & parts.keys() & pooled.keys()):
        skin[name],reports[name],logs[name] = optimize_features(name,parts[name],pooled[name]["median"])
    return dict(schema=SCHEMA,engine=VERSION,ambient=p,skin=skin,approved_by_user=False),reports,logs
