"""Ordered, deterministic script-only color layers for Agent recipes."""
import cv2
import numpy as np
import color_grade as grade
import working_color as work

from retouch_core import check, fields, number, maximum
from region_grade import grid_indices

LEGACY = "changzhao.color/1"
VERSION = "changzhao.color/2"
MAX_STEPS = 12
CHANNELS = ("rgb", "r", "g", "b")
POINTS = dict(min_items=2, max_items=256, min=0, max=255, endpoints=[0,255],
              interpolation="linear", unit="8-bit sRGB", identity=[[0,0],[255,255]])
# min, max, default (None means required), unit
COMMON = {"opacity": (0, 1, 1, "fraction")}
SPECS = {
    "curves": COMMON,
    "hsl": {**COMMON, "center": (0,360,None,"degrees"),
            "width": (0,180,None,"degrees either side of center"),
            "falloff": (0,180,0,"additional degrees per side, smoothstep"),
            "hue": (-180,180,0,"degrees"), "saturation": (-100,100,0,"percentage points"),
            "lightness": (-100,100,0,"percentage points")},
    **{name:{**COMMON,**spec} for name,spec in grade.NUMERIC.items()}
}


def describe():
    ops = {}
    for op, spec in SPECS.items():
        ops[op] = {k:dict(min=lo,max=hi,default=d,required=d is None,unit=u)
                   for k,(lo,hi,d,u) in spec.items()}
    ops["curves"].update(channel=dict(choices=CHANNELS,default="rgb"),
                         points=dict(POINTS,required=True,order="strictly increasing input"))
    return dict(version=VERSION, readable_versions=[LEGACY,VERSION], max_steps=MAX_STEPS,
                operations=grade.describe(ops),
                identity=dict(curves=POINTS["identity"],hsl=dict(hue=0,saturation=0,lightness=0),
                              selective_color="all CMYK zero",color_balance="zero offsets",
                              channel_mixer="default matrix and zero bias",split_tone="zero strengths",
                              gradient_map="opacity 0"),
                policy="Float encoded RGB. Default sRGB luma weights 0.299/0.587/0.114. "
                       "Wide exports use working RGB primaries for luma and working-space curves. "
                       "Opacity per step, selection once at end. Only fully opaque pixels. "
                       "HSL skips exact neutrals. Width + falloff <= 180. Hue wraps at 360.")


def validate(adjust):
    fields(adjust, ("color","steps"), "color layer")
    check(adjust["color"] in (LEGACY,VERSION), "unsupported color engine version")
    steps=adjust["steps"]
    check(isinstance(steps,list) and 1<=len(steps)<=MAX_STEPS, "invalid number of steps")
    result=[]
    for i,raw in enumerate(steps):
        check(isinstance(raw,dict) and isinstance(raw.get("op"),str) and raw["op"] in SPECS,
              f"unsupported color operation at step {i}")
        op=raw["op"]
        if adjust["color"]==LEGACY:
            check(op in ("curves","hsl") and "luma" not in raw,"operation needs color/2")
        args=dict(op=op)
        if "luma" in raw:
            args["luma"]=grade.validate_luma(raw["luma"])
        for k,(lo,hi,default,_) in SPECS[op].items():
            v=raw.get(k,default)
            number(v,lo,hi,f"steps[{i}].{k}")
            args[k]=v
        if op=="curves":
            channel=raw.get("channel","rgb")
            check(channel in CHANNELS,"invalid curves channel")
            pts=raw.get("points")
            check(isinstance(pts,list) and POINTS["min_items"]<=len(pts)<=POINTS["max_items"],
                  "expected a list of curve points")
            previous=-1
            for pair in pts:
                check(isinstance(pair,list) and len(pair)==2,"expected [input,output]")
                for v in pair:
                    number(v,POINTS["min"],POINTS["max"],"curve coordinate")
                check(pair[0]>previous,"curve inputs must increase")
                previous=pair[0]
            check([pts[0][0],pts[-1][0]]==POINTS["endpoints"],"curve inputs must span 0..255")
            args.update(channel=channel,points=pts)
        elif op=="hsl":
            check(args["width"]+args["falloff"]<=180,"HSL width + falloff exceeds 180")
        else:
            grade.validate_extra(raw,args)
        check(not raw.keys()-args.keys(),f"unknown fields at step {i}")
        result.append(args)
    return result


def transform(rgb,steps,working_profile="sRGB",*,encoded=None):
    """Use original native samples for luma gates. Optional float input is consumed in place."""
    weights=grade.Y if working_profile=="sRGB" else np.array(work.WEIGHTS[working_profile],np.float32)
    peak=maximum(rgb)
    a=rgb.astype(np.float32)/peak if encoded is None else encoded
    baseline=None
    for p in steps:
        if p["opacity"]==0:
            continue
        if "luma" in p:
            if baseline is None:
                baseline=grade.luma8(rgb,weights)
            weight=grade.luma_table(p["luma"],peak)[baseline,None]
            if not weight.any():
                continue
            previous=a.copy()
        if p["op"]=="curves":
            channel=p["channel"]
            x=a if channel=="rgb" else a[:,"rgb".index(channel)]
            xp,yp=np.asarray(p["points"],np.float64).T
            y=np.interp(x*255,xp,yp).astype(np.float32)/255
            x+=p["opacity"]*(y-x)
        elif p["op"]!="hsl":
            target=np.clip(grade.grade(a,p,weights),0,1)
            a+=p["opacity"]*(target-a)
        elif p["hue"] or p["saturation"] or p["lightness"]:
            hls=cv2.cvtColor(a[:,None,:],cv2.COLOR_RGB2HLS)[:,0,:]
            h,l,s=hls.T
            distance=np.abs((h-p["center"]+180)%360-180)
            if p["falloff"]:
                t=np.clip((distance-p["width"])/p["falloff"],0,1)
                w=1-t*t*(3-2*t)
            else:
                w=(distance<=p["width"]).astype(np.float32)
            w[s==0]=0
            h[:]=(h+w*p["hue"])%360
            l[:]=np.clip(l+w*(p["lightness"]/100),0,1)
            s[:]=np.clip(s+w*(p["saturation"]/100),0,1)
            out=cv2.cvtColor(hls[:,None,:],cv2.COLOR_HLS2RGB)[:,0,:]
            out[w==0]=a[w==0]
            a+=p["opacity"]*(out-a)
        np.clip(a,0,1,out=a)
        if "luma" in p:
            a=previous+weight*(a-previous)
    return a*peak


def apply(frame,grid,adjust,window=None,*,working_profile="sRGB"):
    steps=validate(adjust)
    h,w=frame.shape[:2]
    H,W,top,left=window or (h,w,0,0)
    xs=grid_indices(W,left,left+w)
    changed=0
    for y in range(0,h,64):
        tile=frame[y:y+64]
        ys=grid_indices(H,top+y,top+y+len(tile))
        weight=grid[np.ix_(ys,xs)]
        if tile.shape[2]==4:
            weight[tile[...,3]!=maximum(frame)]=0
        pick=weight>0
        if not pick.any():
            continue
        rgb=tile[...,:3][pick]
        target=transform(rgb,steps,working_profile)
        alpha=weight[pick,None].astype(np.float32)/255
        out=np.rint(rgb+(target-rgb)*alpha).clip(0,maximum(frame)).astype(frame.dtype)
        changed+=int(np.count_nonzero(np.any(out!=rgb,axis=1)))
        tile[...,:3][pick]=out
    return changed
