"""M2.6 grading primitives. Work in encoded RGB on N x 3 float32 strips."""
import colorsys
from copy import deepcopy

import cv2
import numpy as np
from retouch_core import check, number

Y = np.array([.299,.587,.114],np.float32)
BANDS = ("shadows","midtones","highlights")
GROUPS = ("reds","greens","blues","cyans","magentas","yellows","whites","neutrals","blacks")
IDENTITY = [[100,0,0],[0,100,0],[0,0,100]]
LUMA = {"low":0,"high":255,"feather":0}
# Numerical parameter contracts use the same (min, max, default, unit) form as M2.5.
CMYK = ("cyan","magenta","yellow","black")
NUMERIC = {
    "selective_color": {k:(-100,100,0,"percent") for k in CMYK},
    "color_balance": {},
    "gradient_map": {},
    "channel_mixer": {},
    "split_tone": {
        "shadow_hue":(0,360,220,"degrees"), "highlight_hue":(0,360,40,"degrees"),
        "shadow_strength":(0,100,0,"percent"), "highlight_strength":(0,100,0,"percent"),
        "balance":(-100,100,0,"positive favors highlights")
    }
}
VECTORS = {
    "color_balance": {k:(-100,100,[0,0,0],"RGB offsets in 8-bit levels") for k in BANDS},
    "channel_mixer": {"bias":(-255,255,[0,0,0],"RGB offsets in 8-bit levels")}
}
MAX_STOPS = 32


def describe(ops):
    for op,spec in VECTORS.items():
        for name,(lo,hi,default,unit) in spec.items():
            ops[op][name]=dict(min=lo,max=hi,default=default,unit=unit,length=3)
    ops["selective_color"].update(group=dict(choices=GROUPS,required=True),
                                  mode=dict(choices=["absolute","relative"],default="absolute"))
    ops["color_balance"]["preserve_luma"]=dict(type="boolean",default=True)
    ops["channel_mixer"]["matrix"]=dict(shape=[3,3],min=-200,max=200,default=IDENTITY,
                                         unit="percent, each row maps input RGB to one output channel")
    ops["gradient_map"]["stops"]=dict(required=True,min_items=2,max_items=MAX_STOPS,
        item="[position, [R,G,B]], all values 0..255",order="strictly increasing from 0 to 255",
        interpolation="linear sRGB")
    for op in ops.values():
        op["luma"]=dict(default=LUMA,min=0,max=255,unit="integer 8-bit input luma",
                        rule="inclusive low..high, smoothstep feather outside each edge")
    return deepcopy(ops)


def validate_luma(spec):
    check(isinstance(spec,dict) and spec and spec.keys()<=LUMA.keys(),"invalid luma fields")
    result={**LUMA,**spec}
    for k,v in result.items():
        check(type(v) is int and 0<=v<=255,f"luma.{k} must be an integer in 0..255")
    check(result["low"]<=result["high"],"luma.low must not exceed luma.high")
    return result


def vector(v,lo,hi,name):
    check(isinstance(v,list) and len(v)==3,f"{name} requires three RGB values")
    for value in v:
        number(value,lo,hi,name)
    return v.copy()


def validate_extra(raw,args):
    op=args["op"]
    for name,(lo,hi,default,_) in VECTORS.get(op,{}).items():
        args[name]=vector(raw.get(name,default),lo,hi,name)
    if op=="selective_color":
        group=raw.get("group")
        mode=raw.get("mode","absolute")
        check(group in GROUPS and mode in ("absolute","relative"),"invalid selective color group or mode")
        args.update(group=group,mode=mode)
    elif op=="color_balance":
        flag=raw.get("preserve_luma",True)
        check(type(flag) is bool,"preserve_luma must be boolean")
        args["preserve_luma"]=flag
    elif op=="channel_mixer":
        matrix=raw.get("matrix",IDENTITY)
        check(isinstance(matrix,list) and len(matrix)==3,"expected a 3 by 3 matrix")
        args["matrix"]=[vector(row,-200,200,"matrix") for row in matrix]
    elif op=="gradient_map":
        stops=raw.get("stops")
        check(isinstance(stops,list) and 2<=len(stops)<=MAX_STOPS,"expected gradient stops")
        previous=-1
        for stop in stops:
            check(isinstance(stop,list) and len(stop)==2,"expected [position, [r,g,b]]")
            x,rgb=stop
            number(x,0,255,"stop position")
            check(x>previous,"gradient positions must increase")
            vector(rgb,0,255,"stop RGB")
            previous=x
        check(stops[0][0]==0 and stops[-1][0]==255,"gradient must span 0..255")
        args["stops"]=deepcopy(stops)


def smoothstep(x):
    t=np.clip(x,0,1)
    return t*t*(3-2*t)


def luma_table(spec,peak=255):
    values=np.arange(peak+1,dtype=np.float32)/(peak//255)
    distance=np.maximum(spec["low"]-values,values-spec["high"])
    if not spec["feather"]:
        return (distance<=0).astype(np.float32)
    return smoothstep(1-distance/spec["feather"])


def luma8(rgb,weights=Y):
    if weights is not Y:
        return np.rint(luma(rgb.astype(np.float32),weights)).clip(0,np.iinfo(rgb.dtype).max).astype(rgb.dtype).ravel()
    return cv2.cvtColor(rgb.reshape(-1,1,3),cv2.COLOR_RGB2GRAY).reshape(-1)


def luma(a,weights=Y):
    return (a[:,0]*weights[0]+a[:,1]*weights[1]+a[:,2]*weights[2])[:,None]


def tint(a,delta,weights=Y):
    # Project the offset into the constant-luma plane, then shorten it to fit gamut.
    delta=delta-luma(delta,weights)
    bound=np.where(delta>0,1-a,a)
    scale=(bound/np.maximum(np.abs(delta),1e-12))
    scale[delta==0]=1
    return a+delta*np.minimum(1,scale.min(axis=1,keepdims=True))


def selective(a,p):
    idx=GROUPS.index(p["group"])
    if idx<6:
        primary=idx%3
        x=a[:,primary]
        y,z=a[:,(primary+1)%3],a[:,(primary+2)%3]
        weight=np.maximum(0,x-np.maximum(y,z) if idx<3 else np.minimum(y,z)-x)
    else:
        lo,hi=a.min(axis=1),a.max(axis=1)
        white,black=np.maximum(0,2*lo-1),np.maximum(0,1-2*hi)
        weight=(white,np.maximum(0,1-hi+lo-white-black),black)[idx-6]
    ink=np.array([p[k] for k in CMYK[:3]],np.float32)
    delta=-(ink+p["black"])/100
    if p["mode"]=="relative":
        delta=delta*np.where(delta>0,1-a,a)
    return a+weight[:,None]*delta


def grade(a,p,coefficients=Y):
    op=p["op"]
    if op=="selective_color":
        return selective(a,p)
    if op=="channel_mixer":
        matrix=np.asarray(p["matrix"],np.float32)/100
        offset=np.asarray(p["bias"],np.float32)/255
        return cv2.transform(a[:,None,:],matrix)[:,0,:]+offset
    y=luma(a,coefficients)
    if op=="gradient_map":
        xp,colors=zip(*p["stops"])
        return np.stack([np.interp(y[:,0]*255,xp,channel) for channel in zip(*colors)],
                        axis=1).astype(np.float32)/255
    if op=="color_balance":
        dark,light=smoothstep(1-2*y),smoothstep(2*y-1)
        weights=(dark,1-dark-light,light)
        delta=sum(w*np.asarray(p[name],np.float32) for w,name in zip(weights,BANDS))/255
        return tint(a,delta,coefficients) if p["preserve_luma"] else a+delta
    check(op=="split_tone","unknown grading operation")
    mix=smoothstep(y+p["balance"]/200)
    def hue(name):
        rgb=colorsys.hsv_to_rgb(p[name+"_hue"]/360,1,1)
        return np.asarray(rgb,np.float32)*(p[name+"_strength"]/100)
    return tint(a,(1-mix)*hue("shadow")+mix*hue("highlight"),coefficients)
