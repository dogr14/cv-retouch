"""Source-bound, 8-bit local selections. Apply after portrait rendering."""
import hashlib
import cv2
import numpy as np
from PIL import Image
from region_grade import grid_indices
from retouch_core import check, maximum, levels, quantize
import color_ops
import working_color as work

RANGES={"exposure":[-50,50],"warmth":[-30,30],"saturation":[-50,50],
        "smooth":[0,100],"sculpt":[-100,100]}
MAX_LAYERS=8
TOOL_TILE=1024
TOOLS={"dodge":"减淡","burn":"加深","high_pass":"高反差保留","unsharp":"USM 锐化",
       "blur":"高斯模糊","grayscale":"去色","invert":"反相","levels":"色阶","curves":"曲线"}
MODES=("normal","multiply","screen","overlay","soft_light","darken","lighten","difference")


def validate_tool(p):
    check(isinstance(p,dict) and set(p)=={"tool","opacity","blend","feather","strength"},
          "无效的工具参数")
    check(isinstance(p["tool"],str) and p["tool"] in TOOLS and p["blend"] in MODES,"未知工具或混合模式")
    for k,lo,hi in (("opacity",0,100),("feather",0,64),("strength",1,100)):
        check(type(p[k]) is int and lo<=p[k]<=hi,f"{k} 需要 {lo}–{hi} 的整数")


def inward_feather(grid,radius):
    if not radius:
        return grid
    return np.minimum(grid,cv2.GaussianBlur(grid,(0,0),radius))


def apply_tool(frame,grid,p,window=None):
    op=p["tool"]
    s=p["strength"]/100
    params={"dodge":dict(ev=s),"burn":dict(ev=s),"unsharp":dict(amount=2*s,radius=1.5),
            "blur":dict(radius=10*s),"high_pass":dict(radius=10*s),"levels":dict(gamma=1+s),
            "curves":dict(points=[[0,0],[64,64-24*s],[192,192+24*s],[255,255]])}
    return apply_filter(frame,grid,p,params.get(op,{}),window)


def apply_filter(frame,grid,p,args,window=None):
    """Apply one validated portrait filter. Neighbour operations read stable tiles."""
    from portrait_tools import blend, effect
    op=p["tool"]
    # Feather inward only, so excluded cells never acquire nonzero weight.
    grid=inward_feather(grid,p["feather"])
    h,w=frame.shape[:2]
    H,W,top,left=window or (h,w,0,0)
    ys,xs=grid_indices(H,top,top+h),grid_indices(W,left,left+w)
    # Bound the grid first, before expanding the mask to native resolution.
    gx,gy,gw,gh=cv2.boundingRect(grid)
    x,right=xs.searchsorted([gx,gx+gw])
    y,bottom=ys.searchsorted([gy,gy+gh])
    if x==right or y==bottom or not p["opacity"]:
        return 0
    pad=int(np.ceil(4*args.get("radius",0)))+1
    # Neighbouring kernels must read the original pixels, never a finished tile.
    source=frame
    if "radius" in args and (bottom-y>TOOL_TILE or right-x>TOOL_TILE):
        source=frame.copy()

    def tile(t,l):
        b,r=min(t+TOOL_TILE,bottom),min(l+TOOL_TILE,right)
        mask=grid[np.ix_(ys[t:b],xs[l:r])]
        if frame.shape[2]==4:
            mask[frame[t:b,l:r,3]!=maximum(frame)]=0
        if not mask.any():
            return 0
        y0,x0=max(0,t-pad),max(0,l-pad)
        patch=source[y0:b+pad,x0:r+pad,:3].astype(np.float32)/maximum(frame)
        centre=np.s_[t-y0:b-y0,l-x0:r-x0]
        a=patch[centre]
        # effect consumes parameters, so each tile needs its own dictionary.
        filtered=effect(patch,op,args.copy(),None)[centre]
        target=blend(a,np.clip(filtered,0,1),p["blend"])
        weight=mask[...,None].astype(np.float32)*(p["opacity"]/25500)
        out=np.rint((a+weight*(target-a))*maximum(frame)).clip(0,maximum(frame)).astype(frame.dtype)
        rgb=frame[t:b,l:r,:3]
        changed=int(np.count_nonzero(np.any(out!=rgb,axis=2)))
        rgb[:]=out
        return changed

    return sum(tile(t,l) for t in range(y,bottom,TOOL_TILE) for l in range(x,right,TOOL_TILE))


def validate(p):
    if isinstance(p,dict) and "face_slim" in p:
        import face_slim
        check(set(p)=={"context","face_slim"} and isinstance(p["context"],dict),"缺少冻结人脸定位")
        return face_slim.validate(p["face_slim"])
    if isinstance(p,dict) and "color" in p:
        color_ops.validate(p)
        return
    if isinstance(p,dict) and "tool" in p:
        return validate_tool(p)
    if isinstance(p,dict) and "headroom" in p:
        check(set(p)=={"exposure","warmth","saturation","headroom"} and p["headroom"] is True
              and p["warmth"]==p["saturation"]==0,"invalid protected exposure layer")
        p={k:v for k,v in p.items() if k!="headroom"}
    check(isinstance(p,dict) and {"exposure","warmth","saturation"}<=p.keys()<=RANGES.keys(),
          "expected exposure, warmth, saturation and optional smooth, sculpt")
    for k,(lo,hi) in RANGES.items():
        v=p.get(k,0)
        check(type(v) is int and lo<=v<=hi,f"{k} must be an integer in [{lo}, {hi}]")


def apply(frame,grid,p,skin=None,*,window=None,working_profile="sRGB"):
    """In place. Exposure in hundredths of an EV. Preserve legacy sRGB gamma approximation."""
    validate(p)
    check(grid.shape==(1024,1024) and grid.dtype==np.uint8,"invalid local mask")
    if "face_slim" in p:
        import face_slim
        return face_slim.render(frame,grid,p["context"],p["face_slim"])["changed"]
    if "color" in p:
        return color_ops.apply(frame,grid,p,window,working_profile=working_profile)
    if "tool" in p:
        return apply_tool(frame,grid,p,window)
    h,w=frame.shape[:2]
    H,W,y0,x0=window or (h,w,0,0)
    smooth,sculpt=p.get("smooth",0)/100,p.get("sculpt",0)/100
    if smooth:
        check(skin is not None and skin.shape==grid.shape,"missing frozen skin weights")
    if smooth or sculpt:
        # Freeze luminance before any tile is written, including the blur halos.
        luminance=cv2.cvtColor(frame,cv2.COLOR_RGB2GRAY)
        fine=max(2,min(10,round(min(H,W)/800)))
        wide=5*fine
    xs=grid_indices(W,x0,x0+w)
    count=0
    for top in range(0,h,256):
        tile=frame[top:top+256]
        ys=grid_indices(H,y0+top,y0+top+len(tile))
        alpha=grid[np.ix_(ys,xs)]
        if tile.shape[2]==4:
            alpha[tile[:,:,3]!=maximum(tile)]=0
        y,x=np.nonzero(alpha)
        if not len(y):
            continue
        original=tile[y,x,:3]
        rgb=levels(original)
        weights=np.array(work.WEIGHTS[working_profile],np.float32)
        if working_profile=="sRGB":
            gray=np.sum(rgb*weights,axis=1,keepdims=True)
            target=(rgb+(rgb-gray)*(p["saturation"]/100))*2**(p["exposure"]/220)
        elif p["saturation"] or p["exposure"]:
            linear=work.linear(rgb/255,working_profile)
            gray=np.sum(linear*weights,axis=1,keepdims=True)
            target=(linear+(linear-gray)*(p["saturation"]/100))*2**(p["exposure"]/100)
            target=work.encode(np.clip(target,0,1),working_profile)*255
        else:
            target=rgb.copy()
        target+=np.array([.5,0,-.5],np.float32)*p["warmth"]
        if smooth or sculpt:
            halo=wide if sculpt else fine
            start=max(0,top-halo)
            patch=levels(luminance[start:top+len(tile)+halo])
            iy=y+top-start
            light=patch[iy,x]
            mid=cv2.blur(patch,(2*fine+1,)*2)[iy,x]
            if smooth:
                delta=mid-light
                gate=skin[ys[y],xs[x]].astype(np.float32)/255
                target+=(smooth*gate*delta/(1+(delta/10)**2))[:,None]
            if sculpt:
                low=cv2.blur(patch,(2*wide+1,)*2)[iy,x]
                target+=(sculpt*np.clip((mid-low)*.45,-12,12))[:,None]
        out=quantize(rgb+(target-rgb)*(alpha[y,x,None]/np.float32(255)),frame.dtype)
        if p.get("headroom"):
            # Match portrait_pipeline.prevent_clipping without allocating a second frame.
            peak=maximum(frame)
            out[(out==peak)&(original!=peak)]=peak-1
            out[(out==0)&(rgb!=0)]=1
        count+=int(np.any(out!=original,axis=1).sum())
        tile[y,x,:3]=out
    return count


def entries(local):
    return local if isinstance(local,list) else [local]


def filenames(local):
    if isinstance(local,list):
        return [f"local-{i+1:02}.png" for i in range(len(local))]
    return ["local.png"]


def render(frame,local,skin,*,working_profile="sRGB"):
    layers=entries(local)
    check(1<=len(layers)<=MAX_LAYERS,"invalid layer count")
    before=frame[:,:,:3].copy() if len(layers)>1 else None
    results=[]
    for grid,info in layers:
        p=info["adjust"]
        if "face_slim" in p:
            import face_slim
            validate(p)
            stats=face_slim.render(frame,grid,p["context"],p["face_slim"])
            check(info.get("geometry",stats)==stats,"瘦脸重放与原记录不一致")
            results.append(dict(info,changed=stats["changed"],geometry=stats))
        else:
            results.append(dict(info,changed=apply(frame,grid,p,skin,working_profile=working_profile)))
    if not isinstance(local,list):
        return results[0]
    count=results[0]["changed"]
    if before is not None:
        count=sum(int(np.any(frame[i:i+256,:,:3]!=before[i:i+256],axis=2).sum())
                  for i in range(0,len(frame),256))
    return dict(layers=results,changed=count)


def freeze(folder,frame,local,skin=None,*,working_profile="sRGB"):
    result=render(frame,local,skin,working_profile=working_profile)
    records=result["layers"] if isinstance(local,list) else [result]
    for (grid,_),info,name in zip(entries(local),records,filenames(local)):
        path=folder/name
        Image.fromarray(grid).save(path)
        info["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def restore(recipe,info):
    if "layers" in info:
        layers=info["layers"]
        check(isinstance(layers,list) and 1<=len(layers)<=MAX_LAYERS,"invalid layer count")
        return [_read(recipe.parent/name,row) for name,row in zip(filenames(layers),layers)]
    return _read(recipe.parent/"local.png",info)


def _read(path,info):
    check(hashlib.sha256(path.read_bytes()).hexdigest()==info["sha256"],"local mask checksum mismatch")
    with Image.open(path) as im:
        check(im.mode=="L" and im.size==(1024,1024),"invalid local mask")
        return np.array(im),info
