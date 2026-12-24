"""M1.1: bounded, region-specific photographic grading on CPU."""
from retouch_core import check, cv2, np, number
from segment_gpu import LABELS
from style_core import clipping, describe, safe_clip

VERSION = "m1.1"
MIN_PIXELS = 64
# Maximum absolute value and search increment. Skin limits also apply to edits.
RANGES = {
    "hue": (10, 1), "saturation": (24, 2), "lightness": (10, 1),
    "shadows": (12, 2), "highlights": (12, 2), "warmth": (12, 1)
}
SKIN = {"face_skin", "body_skin"}
SKIN_LIMITS = dict(hue=0, saturation=10, lightness=4, shadows=4, highlights=4, warmth=4)
ZERO = dict.fromkeys(RANGES, 0)


def axes(name):
    check(name in LABELS, "unknown region")
    return {k: (SKIN_LIMITS[k] if name in SKIN else limit, step)
            for k, (limit, step) in RANGES.items()}


def validate_params(params):
    check(isinstance(params, dict) and params.keys() <= set(LABELS), "unknown region")
    for name, values in params.items():
        check(isinstance(values, dict) and values.keys() == RANGES.keys(), "invalid HSL settings")
        for key,(limit,step) in axes(name).items():
            number(values[key], -limit, limit, name+"."+key)
            check(values[key] % step == 0, key+": off grid")


def masks(labels, landmarks=None):
    """An inward feather, not a blur across different semantic labels."""
    check(labels.shape == (256,256) and labels.dtype == np.uint8 and
          labels.max() < len(LABELS), "invalid labels")
    ids = cv2.resize(labels, (1024,1024), interpolation=cv2.INTER_NEAREST)
    return feather(ids,landmarks)


def feather(ids,landmarks=None,width=6):
    alpha = np.zeros(ids.shape, np.float32)
    for index in np.unique(ids):
        inside = (ids == index).astype(np.uint8)
        d = cv2.distanceTransform(inside, cv2.DIST_L2, 5)
        t = np.clip((d-1)/width, 0, 1)
        alpha += t*t*(3-2*t)
    if landmarks is not None:
        from portrait import face_exclusions
        alpha *= face_exclusions(landmarks, alpha.shape, np.zeros(2), np.array([1023,1023]))
    return ids, np.rint(alpha*255).astype(np.uint8)


def adjust(rgb, values, weight, skin=False):
    """Transform only selected pixels. No channel or pixel resampling outside them."""
    if not any(values.values()) or not len(rgb):
        return rgb.copy()
    peak=np.iinfo(rgb.dtype).max
    px = rgb.reshape(-1,1,3).astype(np.float32)/peak
    hls = cv2.cvtColor(px, cv2.COLOR_RGB2HLS)
    hue, light, sat = cv2.split(hls)
    chroma = np.ptp(px, axis=2)
    hue = (hue + values["hue"]*np.clip(chroma/.12,0,1)) % 360
    sat = np.clip(sat*(1+values["saturation"]*.01),0,1)
    # Radius-free tonal adjustment so ROI, tiles and native rendering agree.
    envelope = 4*light*(1-light)
    delta = (values["lightness"] + values["shadows"]*(1-light)**2
             + values["highlights"]*light**2)
    new_l = np.clip(light+.01*envelope*delta,0,1)
    out = cv2.cvtColor(cv2.merge((hue,new_l,sat)), cv2.COLOR_HLS2RGB)
    warmth = values["warmth"] * envelope / 255
    out[:,:,0] += warmth
    out[:,:,2] -= warmth
    mix = weight.reshape(-1,1).astype(np.float32)/255
    if skin:
        # Reduce touching saturated makeup even when the classifier labels it skin.
        mix *= np.clip((.52-chroma)/.25,0,1)
    result = px+(np.clip(out,0,1)-px)*mix[:,:,None]
    return np.rint(result*peak).clip(0,peak).astype(rgb.dtype).reshape(rgb.shape)


def grid_indices(length, start=0, stop=None):
    return np.minimum(1023, ((np.arange(start,length if stop is None else stop)+.5)*1024/length).astype(int))


def render(image, maps, params, roi=None):
    """Native coordinates for all crops. Never change transparent RGB or Alpha."""
    validate_params(params)
    h,w = image.shape[:2]
    left,top,right,bottom = roi or (0,0,w,h)
    check(0<=left<right<=w and 0<=top<bottom<=h, "invalid crop")
    result = image[top:bottom,left:right].copy()
    xs = grid_indices(w,left,right)
    for y in range(top,bottom,256):
        block = result[y-top:y-top+256]
        ys = grid_indices(h,y,y+len(block))
        ids,weights = [a[np.ix_(ys,xs)] for a in maps]
        if block.shape[2]==4:
            weights[block[:,:,3]!=np.iinfo(block.dtype).max] = 0
        rgb = block[:,:,:3]
        for name,values in params.items():
            if not any(values.values()):
                continue
            selected = (ids==LABELS.index(name)) & (weights>0)
            rgb[selected] = adjust(rgb[selected], values, weights[selected], name in SKIN)
    return result


def samples(image,maps):
    """Same coordinate grid for fitting, baseline and final checks."""
    h,w = image.shape[:2]
    step = max(1,int(np.ceil(np.sqrt(h*w/64000))))
    ys,xs = [np.arange(step//2,n,step) for n in (h,w)]
    check(len(ys)*len(xs)>0, "empty sampling grid")
    pixels = image[np.ix_(ys,xs)]
    ids,weight = [a[np.ix_(grid_indices(h)[ys],grid_indices(w)[xs])] for a in maps]
    if pixels.shape[2]==4:
        weight[pixels[:,:,3]!=np.iinfo(pixels.dtype).max]=0
    regions = {}
    for i,key in enumerate(LABELS):
        valid = (ids==i) & (weight>=128)
        if valid.sum()>=MIN_PIXELS:
            regions[key] = (pixels[valid,:3],weight[valid])
    return regions


def features(rgb):
    stats = describe(rgb)
    lab = cv2.cvtColor(rgb.reshape(-1,1,3).astype(np.float32)/(65535 if rgb.dtype==np.uint16 else 255),cv2.COLOR_RGB2Lab)[:,0]
    angle = np.arctan2(lab[:,2],lab[:,1])
    mean = np.exp(1j*angle).mean()
    return {**stats, "hue":float(np.angle(mean,deg=True)), "coherence":float(abs(mean)),
            "n":len(rgb), **clipping(rgb)}


def angle_delta(a,b):
    return (a-b+180)%360-180


def make_goal(name,base,ref):
    """Do not treat a different costume, shadow or complexion as an absolute target."""
    skin = name in SKIN
    distance = abs(base["L50"]-ref["L50"])
    hue_gap = abs(angle_delta(ref["hue"],base["hue"]))
    compatible = (not skin and min(base["coherence"],ref["coherence"])>.45
                  and min(base["C50"],ref["C50"])>10 and hue_gap<=35)
    confidence = min(1,ref["n"]/350,base["n"]/350)
    warnings = []
    if distance>25:
        confidence *= .45
        warnings.append("large_light_difference")
    if skin and (ref["L50"]<38 or ref["L90"]-ref["L10"]>60):
        warnings.append("ambiguous_skin_lighting")
        confidence = 0
    if not compatible and not skin:
        warnings.append("hue_transfer_disabled")
    low_chroma = base["C50"]<10 and ref["C50"]<10
    goals = {}
    def aim(key,factor,limit,scale):
        diff = np.clip((ref[key]-base[key])*factor,-limit,limit)
        goals[key] = [float(base[key]+confidence*diff),scale]
    for channel in ("L10","L50","L90"):
        aim(channel,.35 if skin else .45,3 if skin else 8,2 if skin else 4)
    aim("C50", .25 if skin else .4, 2 if skin else 5, 2 if skin else 3)
    if skin or low_chroma:
        aim("b50", .22 if skin else .45, 2 if skin else 4, 1.5)
    if compatible:
        goals["hue"] = [float(base["hue"]+np.clip(angle_delta(ref["hue"],base["hue"])*.4,-8,8)*confidence),5]
    return goals,warnings


def measure(feat,base,goal,skin):
    # Confidence is already reflected in the maximum shifts of the goal.
    errors = []
    for k,(target,scale) in goal.items():
        difference = angle_delta(feat[k],target) if k=="hue" else feat[k]-target
        errors.append(abs(difference)/scale)
    da,db = feat["a50"]-base["a50"],feat["b50"]-base["b50"]
    drift = float(np.hypot(da,db))
    dl = feat["L50"]-base["L50"]
    guards = []
    if not safe_clip({k:base[k] for k in ("black","white")},feat):
        guards.append("clipping")
    if skin and (abs(dl)>3.5 or drift>3):
        guards.append("skin_drift")
    return dict(loss=float(np.mean(errors)),delta_L50=dl,ab_drift=drift,guards=guards)


def adapt(name,source,settings):
    """Keep the first safe point on a quantized path back to identity."""
    rgb,weight = source
    baseline = features(rgb)
    attempts = []
    for fraction in (1,.875,.75,.625,.5,.375,.25,.125,0):
        values = {k:round(settings[k]*fraction/step)*step for k,(_,step) in axes(name).items()}
        if attempts and values == attempts[-1]["parameters"]:
            continue
        feat = features(adjust(rgb,values,weight,name in SKIN))
        result = measure(feat,baseline,{"L50":[baseline["L50"],1]},name in SKIN)
        attempts.append(dict(parameters=values,fraction=fraction,guards=result["guards"]))
        if not result["guards"]:
            return values,attempts
    raise ValueError("no safe adaptation")


def optimize(name,source,reference):
    return optimize_features(name,source,features(reference[0]))


def optimize_features(name,source,ref):
    rgb,weight = source
    base = features(rgb)
    goal,warnings = make_goal(name,base,ref)
    skin = name in SKIN
    bounds = axes(name)
    trials,seen = [],set()
    best = None

    def evaluate(values):
        nonlocal best
        key = tuple(values[k] for k in RANGES)
        if key in seen:
            return
        seen.add(key)
        f = features(adjust(rgb,values,weight,skin))
        result = measure(f,base,goal,skin)
        magnitude = sum((values[k]/limit)**2 for k,(limit,_) in bounds.items() if limit)
        score = result["loss"]+.018*magnitude
        row = dict(parameters=values,score=score,**result)
        trials.append(row)
        if not result["guards"] and (best is None or score<best["score"]-1e-7):
            best = row

    evaluate(ZERO.copy())
    # Cover both ends of each axis, then refine around the winning point.
    for coarse in (True, False):
        if best["score"]<1e-7:
            break
        for k in ("lightness","shadows","highlights","warmth","saturation","hue"):
            limit,step = bounds[k]
            if not limit or (k=="hue" and k not in goal):
                continue
            center = best["parameters"]
            half = round(limit/step/2)*step
            positions = [-limit,-half,0,half,limit] if coarse else [
                center[k]+n*step for n in (-2,-1,1,2)]
            for pos in positions:
                if abs(pos)<=limit:
                    evaluate({**center,k:pos})
    return best["parameters"],dict(source=base,reference=ref,goal=goal,warnings=warnings,
                                   initial=trials[0],selected=best),trials
