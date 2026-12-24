"""Read-only native portrait steps for project-bound CV notebooks."""
import base64
from collections import OrderedDict
import hashlib
import re
import zlib

import cv2
import numpy as np
from PIL import Image

import beauty_warp
import color_agent
import color_metrics
import color_ops
import face_guard
import face_slim
import local_grade
import part_edits
import portrait
import portrait_tools
from preview_cache import POLICY
import retouch_core as core
import smart_regions
import style_m14 as m14
from region_grade import grid_indices, LABELS
from retouch_core import check, number

VERSION="portrait/1"
MAX_STEPS=12
REPAIRS=("heal","clone")
FILTERS={
    "levels":{"black":(0,254),"white":(1,255),"gamma":(.1,10)},
    "curves":{}, "dodge":{"ev":(0,4)}, "burn":{"ev":(0,4)},
    "blur":{"radius":(.1,100)}, "high_pass":{"radius":(.1,100)},
    "unsharp":{"radius":(.1,100),"amount":(0,5),"threshold":(0,255)},
    "grayscale":{}, "invert":{}, "heal":{"radius":(1,30)}, "clone":{}
}
SKIN={"frequency":{"low":(0,1),"high":(0,1)},
      "smooth":{"strength":(0,1),"texture":(0,1),"radius":(0,1),"feather":(0,1)}}
TONES={name:(-3,3) if name=="ev" else (-100,100) for name in part_edits.TONES}
OPTIONS={"scope","protect","limits"}


def describe():
    return dict(pipeline=VERSION,max_steps=MAX_STEPS,regions=LABELS,
                beauty=dict(adjust={k:[-v,v] for k,v in beauty_warp.LIMITS.items()},
                            unit="signed local percent",requires_pose=list(beauty_warp.BODY),
                            silhouette="optional boolean, last step only, transparent RGBA cutout, body parameters only"),
                face_slim=face_slim.REGISTRY,face_slim_mesh=face_slim.MESH_REGISTRY,
                face_slim_curve=face_slim.CURVE_REGISTRY,face_slim_shadow=face_slim.SHADOW_REGISTRY,
                face_slim_extended=face_slim.EXTENDED_REGISTRY,
                scope_one_of=["whole","region","selection"],step_extra_scope={"smart":list(smart_regions.PARTS)},
                step_options=sorted(OPTIONS|{"prevent_clipping"}),limits=color_metrics.LIMITS,
                skin=SKIN,local=local_grade.RANGES,grade=TONES,tone=list(portrait.CURVES),
                tool=dict(names=local_grade.TOOLS,opacity=[0,100],strength=[1,100],
                          feather=[0,64],blend=local_grade.MODES),
                reshape=dict(width=[-12,12],length=[-12,12],angle=[-180,180]),
                liquify="moves [{start:[u,v],end:[u,v],radius:fraction of short edge}], displacement <= 15% of radius. Optional silhouette:true for explicit RGBA contour pushes as the last step.",
                filters=FILTERS,filter_options=dict(blend=local_grade.MODES,opacity=[0,1],feather=[0,64]),
                repair="saved selection or spots [[u,v,radius_px]], clone needs integer dx,dy",
                color=color_ops.describe())


def selection_id(value):
    return isinstance(value,str) and bool(re.fullmatch("[a-f0-9]{64}",value))


def validate_options(p,smart):
    scope=p.get("scope",{"whole":True})
    check(isinstance(scope,dict) and len(scope)==1,"expected one scope")
    if smart and "smart" in scope:
        spec=scope["smart"]
        check(isinstance(spec,dict) and spec.keys()<={"part","point","negative","candidate"},"invalid smart scope")
        smart_regions.validate(spec)
    else:
        check(scope.get("whole") is True or scope.get("region") in LABELS
              or selection_id(scope.get("selection")),"invalid portrait scope")
    protect=p.get("protect",[])
    check(isinstance(protect,list) and len(protect)<=16
          and all(r in LABELS or selection_id(r) for r in protect),"invalid protection references")
    limits=p.get("limits",{})
    check(isinstance(limits,dict) and limits.keys()<=set(color_metrics.LIMITS)
          and all(type(v) is int and v>=0 for v in limits.values()),"invalid portrait limits")


def validate(plan):
    check(plan.get("pipeline")==VERSION and "scope" in plan
          and plan.keys()<=OPTIONS|{"pipeline","steps"},"invalid portrait plan")
    validate_options(plan,False)
    steps=plan.get("steps")
    check(isinstance(steps,list) and 1<=len(steps)<=MAX_STEPS,"expected 1 to 12 portrait steps")
    for step in steps:
        check(isinstance(step,dict) and isinstance(step.get("op"),str),"invalid portrait operation")
        validate_options(step,True)
        op=step["op"]
        args={k:v for k,v in step.items() if k not in OPTIONS and k!="op"}
        check(type(args.pop("prevent_clipping",False)) is bool,"prevent_clipping must be boolean")
        if "silhouette" in step:
            check(op in ("beauty","liquify") and type(step["silhouette"]) is bool,
                  "silhouette must be boolean on beauty or liquify")
            if step["silhouette"]:
                check(step is steps[-1],"外轮廓变形必须放在最后一步，避免选区和关键点错位")
                check(not step.get("prevent_clipping"),"外轮廓变形不支持颜色端点调整")
        if op in FILTERS:
            number(args.pop("opacity",1),0,1,"opacity")
            feather=args.pop("feather",0)
            check(type(feather) is int and 0<=feather<=64,"invalid feather")
            check(args.pop("blend","normal") in local_grade.MODES,"invalid blend")
            if op in ("levels","curves"):
                check(args.pop("channel","rgb") in color_ops.CHANNELS,"invalid channel")
            if op=="levels":
                number(args.get("black",0),0,254,"black")
                number(args.get("white",255),args.get("black",0)+1,255,"white")
            if op=="curves":
                points=args.pop("points",None)
                check(isinstance(points,list) and 2<=len(points)<=256,"invalid curve")
                portrait_tools.effect(np.zeros((1,1,3),np.float32),op,dict(points=points),None)
            if op in REPAIRS:
                if "spots" in args:
                    spots=args.pop("spots")
                    check(isinstance(spots,list) and 1<=len(spots)<=64,"invalid spot list")
                    for spot in spots:
                        check(isinstance(spot,list) and len(spot)==3,"expected [x,y,radius_px]")
                        core.point(spot[:2],"spot")
                        number(spot[2],1,128,"spot.radius_px")
                else:
                    check("selection" in step.get("scope",plan["scope"]),"repair requires spots or a saved selection")
                if op=="clone":
                    for axis in ("dx","dy"):
                        check(type(args.pop(axis,None)) is int,"clone needs integer offsets")
            bounds=FILTERS[op]
        elif op in SKIN:
            bounds=SKIN[op]
            if op=="smooth":
                number(args.get("radius",.001),1e-8,1,"radius")
        elif op=="local":
            check(args.keys()<=local_grade.RANGES.keys(),"invalid local adjustment")
            local_grade.validate(dict(exposure=0,warmth=0,saturation=0)|args)
            continue
        elif op=="tool":
            local_grade.validate_tool(args)
            continue
        elif op=="grade":
            bounds=TONES
        elif op=="tone":
            check(args.pop("preset",None) in portrait.CURVES,"invalid tone preset")
            bounds={"strength":(0,1)}
        elif op=="reshape":
            check("width" in args or "length" in args,"specify width or length")
            bounds={"width":(-12,12),"length":(-12,12),"angle":(-180,180)}
        elif op=="face_slim":
            check(len(steps)==1 and "smart" not in step.get("scope",{}) and not step.get("prevent_clipping"),
                  "自然瘦脸 v1 需要独立步骤和冻结选区，不能修改颜色端点")
            face_slim.validate(dict(op=op,**args))
            if "boundary" in args:
                check("selection" in plan["scope"],"下颌交界需要明确保存的小范围选区")
            continue
        elif op=="beauty":
            beauty_warp.validate(args)
            continue
        elif op=="liquify":
            args.pop("silhouette",None)
            moves=args.get("moves")
            check(set(args)=={"moves"} and isinstance(moves,list) and 1<=len(moves)<=32,"invalid moves")
            for move in moves:
                core.fields(move,("start","end","radius"),"move")
                core.point(move["start"],"start")
                core.point(move["end"],"end")
                number(move["radius"],1e-8,1,"radius")
            continue
        elif op=="color":
            check(set(args)=={"steps"},"expected color steps")
            color_ops.validate(dict(color=color_ops.VERSION,steps=args["steps"]))
            continue
        else:
            raise ValueError("unknown portrait operation")
        for key,value in args.items():
            check(key in bounds,"unexpected "+op+" parameter "+key)
            number(value,*bounds[key],key)


def native(frame,grid):
    h,w=frame.shape[:2]
    weight=grid[np.ix_(grid_indices(h),grid_indices(w))]
    if frame.shape[2]==4:
        weight[frame[:,:,3]!=255]=0
    return weight


def mix(frame,edited,weight):
    for i in range(0,len(frame),256):
        region=weight[i:i+256]
        if not region.any():
            continue
        dst=frame[i:i+256,:,:3]
        change=edited[i:i+256,:,:3].astype(np.float32)-dst
        dst[:]=np.rint(dst+change*(region[...,None]/np.float32(255))).astype(np.uint8)


def repair(frame,weight,step):
    """Work only inside a bounded repair patch. Never load arbitrary user paths."""
    h,w=weight.shape
    if "spots" in step:
        spots=np.zeros_like(weight)
        for u,v,r in step["spots"]:
            cv2.circle(spots,(round(u*(w-1)),round(v*(h-1))),round(r),255,-1)
        weight[spots==0]=0
    x,y,bw,bh=cv2.boundingRect(weight)
    check(bw and bh,"empty repair mask")
    check(cv2.countNonZero(weight)<=min(500000,h*w//4),"repair requires a smaller mask")
    op=step["op"]
    if op=="clone":
        dy,dx=step["dy"],step["dx"]
        check(0<=x+dx and x+bw+dx<=w and 0<=y+dy and y+bh+dy<=h,"clone source out of bounds")
        ys,xs=np.nonzero(weight)
        src=frame[ys+dy,xs+dx]
        check(src.shape[1]==3 or (src[:,3]==255).all(),"clone source is not opaque")
        original=frame[ys,xs,:3].astype(np.float32)/255
        target=src[:,:3].astype(np.float32)/255
        alpha=weight[ys,xs,None]
    else:
        radius=step.get("radius",3)
        pad=int(np.ceil(radius))+4
        box=np.s_[max(0,y-pad):y+bh+pad,max(0,x-pad):x+bw+pad]
        patch=frame[box]
        mask=weight[box]
        check(mask.size<=4096**2,"split distant repairs into separate steps")
        if patch.shape[2]==4:
            edge=cv2.dilate((mask>0).astype(np.uint8),np.ones((2*pad+1,2*pad+1),np.uint8))
            check(not np.any((patch[:,:,3]!=255)&(edge>0)),"repair too close to transparency")
        original=patch[:,:,:3].astype(np.float32)/255
        target=portrait_tools.effect(original,op,dict(radius=radius),mask)
        alpha=mask[...,None]
    target=portrait_tools.blend(original,target,step.get("blend","normal"))
    rgb=original+(target-original)*(alpha*(step.get("opacity",1)/np.float32(255)))
    result=np.rint(rgb*255).clip(0,255).astype(np.uint8)
    if op=="clone":
        frame[ys,xs,:3]=result
    else:
        patch[:,:,:3]=result

def skin_pass(frame,grid,skin,landmarks,step):
    h,w=frame.shape[:2]
    # Keep weights on the original 1024 grid until the final resampling.
    mask=native(frame,cv2.multiply(grid,skin,scale=1/255))
    x,y,bw,bh=cv2.boundingRect(mask)
    check(bw and bh,"no skin weights in selection")
    scale=float(np.clip(min(h,w)/5504,.3,1.5))
    pad=int(np.ceil(4*26*scale))+3
    left,top=max(0,x-pad),max(0,y-pad)
    box=np.s_[top:y+bh+pad,left:x+bw+pad]
    local=mask[box]
    if landmarks:
        avoid=portrait.face_exclusions(landmarks,local.shape,np.array([left,top]),np.array([w-1,h-1]))
        local[:]=np.rint(local*avoid).astype(np.uint8)
    if step["op"]=="smooth":
        core.smooth(frame,mask,dict(strength=step.get("strength",.35),texture=step.get("texture",.8),
                                    radius=step.get("radius",.001),feather=step.get("feather",.002)))
    else:
        portrait.frequency_patch(frame[box],local.astype(np.float32)/255,step.get("low",.4),
                                 step.get("high",.12),scale)
    return mask


def contour(frame,grid,landmarks,pose,step):
    """Warp color and coverage together. Keep hidden RGB and all locked bytes intact."""
    check(frame.shape[2]==4 and not frame[...,3].min(),"外轮廓需要带透明背景的 RGBA 抠图")
    h,w=frame.shape[:2]
    if step["op"]=="liquify":
        core.validate_moves(step["moves"],dict(width=w,height=h),"moves")
        field=beauty_warp.Field((h,w),alpha=frame[...,3],moves=step["moves"])
    else:
        field=beauty_warp.Field((h,w),landmarks,pose,step["adjust"],alpha=frame[...,3])
    support=grid[np.ix_(grid_indices(h),grid_indices(w))]
    # Treat partially selected pixels as pinned instead of blending two silhouettes.
    locked=cv2.compare(support,255,cv2.CMP_NE)
    if step["op"]=="beauty":
        beauty_warp.limb_locks(locked,pose,step["adjust"])
    locked[[0,-1],:]=255
    locked[:,[0,-1]]=255
    cv2.dilate(locked,np.ones((3,3),np.uint8),dst=locked)
    field.support(support)
    support[locked!=0]=0
    edited,_,_=core.warp_image(frame,None,locked,[],None,parts=[field])
    crosses=0
    for y in range(0,h,256):
        src,dst=frame[y:y+256],edited[y:y+256]
        a,b=src[...,3],dst[...,3]
        # Preserve the input's hidden bytes even if a pixel becomes transparent.
        np.copyto(dst[...,:3],src[...,:3],where=(b==0)[...,None])
        check(not np.any((src!=dst).any(axis=2)&(support[y:y+256]==0)),"外轮廓超出允许范围")
        crosses+=int(np.count_nonzero((a>=128)!=(b>=128)))
    check(crosses>=max(2,round(min(h,w)*.01)),"目标部位没有足够的可见外轮廓，请检查遮挡、裁切或保护区")
    frame[:]=edited
    return support,None


def apply_step(frame,grid,skin,landmarks,step,*,pose=None,face_ctx=None,geometry=None):
    """Modify a native copy only. Return optional exact mask and color gates."""
    op=step["op"]
    args={k:v for k,v in step.items() if k not in OPTIONS and k not in ("op","prevent_clipping")}
    if op=="face_slim":
        check(face_ctx is not None,"缺少冻结定位")
        stats=face_slim.render(frame,grid,face_ctx,dict(op=op,**args))
        if geometry is not None:
            geometry.update(stats)
        return None,None
    if op=="color":
        layer=dict(color=color_ops.VERSION,steps=args["steps"])
        local_grade.apply(frame,grid,layer)
        return None,color_ops.validate(layer)
    if op in ("local","tool"):
        adjust=args if op=="tool" else dict(exposure=0,warmth=0,saturation=0)|args
        local_grade.apply(frame,grid,adjust,skin)
        return None,None
    if op in SKIN:
        return skin_pass(frame,grid,skin,landmarks,step),None
    if op in FILTERS:
        feather=args.pop("feather",0)
        if op in REPAIRS:
            weight=native(frame,local_grade.inward_feather(grid,feather))
            repair(frame,weight,step)
            return weight,None
        params=dict(tool=op,feather=feather,opacity=args.pop("opacity",1)*100,blend=args.pop("blend","normal"))
        if op in ("blur","high_pass","unsharp"):
            args.setdefault("radius",2)
        local_grade.apply_filter(frame,grid,params,args)
        return None,None
    if op in ("beauty","liquify") and args.get("silhouette"):
        return contour(frame,grid,landmarks,pose,step)
    weight=native(frame,grid)
    if op in ("liquify","reshape","beauty"):
        h,w=weight.shape
        moves=args.get("moves",[])
        core.validate_moves(moves,dict(width=w,height=h),"moves")
        parts=[]
        if op=="beauty":
            if not any(args["adjust"].values()):
                return weight,None
            parts=[beauty_warp.Field((h,w),landmarks,pose,args["adjust"])]
        if op=="reshape":
            check(min(w,h)>1,"image too small")
            x,y,bw,bh=cv2.boundingRect(weight)
            check(bw>1 and bh>1,"empty shape")
            rect=[x/(w-1),y/(h-1),(x+bw-1)/(w-1),(y+bh-1)/(h-1)]
            region=cv2.resize(weight[y:y+bh,x:x+bw],(256,256),interpolation=cv2.INTER_AREA)
            bits=base64.b64encode(np.packbits(region>0)).decode("ascii")
            parts=[part_edits.Part((h,w),dict(rect=rect,semantic_mask=bits,angle=0),args)]
        locked=cv2.compare(weight,0,cv2.CMP_EQ)
        # Leave a one-pixel guard for the bilinear interpolation footprint.
        locked=cv2.dilate(locked,np.ones((3,3),np.uint8))
        if parts:
            # Anchor the image border when the chosen part touches the frame.
            locked[[0,-1],:]=255
            locked[:,[0,-1]]=255
        edited,_,_=core.warp_image(frame,None,locked,moves,None,parts=parts)
        if frame.shape[2]==4:
            check(not np.any((weight>0)&(edited[:,:,3]!=255)),"liquify samples transparent pixels")
    else:
        edited=frame.copy()
        if op=="grade":
            core.grade(edited,dict.fromkeys(TONES,0)|args)
        elif op=="tone":
            portrait.tone(edited,args["preset"],args.get("strength",1))
        else:
            raise ValueError("unsupported operation")
    mix(frame,edited,weight)
    return weight,None


def prevent_clipping(before,after):
    """Retain one code value of headroom for channels that would newly hit an endpoint."""
    count=0
    for top in range(0,len(after),256):
        src=before[top:top+256,:,:3]
        dst=after[top:top+256,:,:3]
        for endpoint,inside in ((0,1),(255,254)):
            affected=(dst==endpoint)&(src!=endpoint)
            count+=int(np.count_nonzero(affected))
            dst[affected]=inside
    return count


class NativeCache:
    """Best effort, per-project LRU. Compressed uint8 differences are exactly reversible."""
    limit=POLICY["native_bytes"]
    per_photo=POLICY["native_per_photo"]

    def __init__(self):
        self.items=OrderedDict()
        self.size=0

    def clear(self,photo=None):
        for key,value in list(self.items.items()):
            if photo is None or value[-1]==photo:
                self.size-=self.items.pop(key)[0]

    def save(self,key,session):
        if key in self.items or session.alpha_mask is not None or getattr(session,"geometry",None):
            return
        if not self.per_photo:
            return
        photo=session.desk.items[session.key].get("parent",session.key)
        blocks=[]
        size=0
        for top in range(0,len(session.frame),256):
            stripe=np.s_[top:top+256]
            block=zlib.compress(session.frame[stripe]-session.base[stripe],1)
            size+=len(block)
            if size>self.limit:
                return
            blocks.append(block)
        same=[k for k,value in self.items.items() if value[-1]==photo]
        for k in same[:max(0,len(same)-self.per_photo+1)]:
            self.size-=self.items.pop(k)[0]
        while self.size+size>self.limit:
            self.size-=self.items.popitem(last=False)[1][0]
        self.items[key]=(size,blocks,session.grids.copy(),session.pixel_sha,photo)
        self.size+=size

    def restore(self,key,session,plan):
        if key not in self.items:
            return
        self.items.move_to_end(key)
        _,blocks,grids,expected,_=self.items[key]
        result=session.base.copy()
        for i,block in enumerate(blocks):
            stripe=result[i*256:i*256+256]
            stripe+=np.frombuffer(zlib.decompress(block),np.uint8).reshape(stripe.shape)
        check(hashlib.sha256(result).hexdigest()==expected,"native cache mismatch")
        session.frame=result
        session.pixel_sha=expected
        session.grids=grids.copy()
        session.done=plan["steps"][:len(grids)]


class Session:
    """One native composition per in-flight run. Never read a preview back as input."""
    def __init__(self,desk,flow,view,plan):
        self.desk=desk
        self.key=flow.key
        self.view=view
        self.stamp=desk.layer_stamp(self.key)
        path=desk.paths[self.key][1]
        rec=m14.read(path)
        self.labels,self.skin=m14.restore_maps(path,rec["maps"])
        self.landmarks=rec.get("landmarks")
        self.grid,self.blocked=color_agent.resolve_grid(desk,self.key,plan,self.labels,
                                                        desk.exclusion(flow.job(view)))
        self.base=self.frame=color_agent.compose(desk,flow,view)
        self.done=[]
        self.grids=[]
        self.alpha_mask=None
        self.geometry={}

    def region(self,step):
        scope=step.get("scope",{"whole":True})
        if "smart" in scope:
            res=self.desk.region(dict(scope["smart"],id=self.key,mask=self.view["mask"]))
            smart=np.frombuffer(base64.b64decode(res["weights"],validate=True),np.uint8).reshape(1024,1024)
            scope={"whole":True}
        else:
            smart=None
        grid,blocked=color_agent.resolve_grid(self.desk,self.key,dict(scope=scope,protect=step.get("protect",[])),
                                              self.labels,self.blocked)
        np.minimum(grid,self.grid,out=grid)
        if smart is not None:
            np.minimum(grid,smart,out=grid)
        check(grid.any(),"step outside the permitted scope")
        return grid,blocked

    def advance(self,plan,proof):
        check(self.stamp==self.desk.layer_stamp(self.key),"source changed")
        check(self.done==plan["steps"][:len(self.done)],"portrait prefix mismatch")
        for step in plan["steps"][len(self.done):]:
            grid,blocked=self.region(step)
            before=self.frame
            after=before.copy()
            pose=None
            if beauty_warp.needs_pose(step):
                source=self.desk.landmark_frame(self.key)
                xy,scores=source.joints()
                pose=(xy/source.scale*(np.array(before.shape[1::-1])-1),scores)
            face_ctx=None
            if step["op"]=="face_slim":
                check(not any("face_slim" in row["adjust"] and row["enabled"] for row in self.view["layers"]),
                      "已有自然瘦脸层，请修改该层或先停用")
                path=self.desk.paths[self.key][1]
                face_ctx=face_guard.for_step(path,m14.read(path),self.desk.paths[self.key][0],step)
                grid=face_guard.face_grid(self.labels,grid,"boundary" in step)
                self.face_bundle=(grid,face_ctx,{k:v for k,v in step.items() if k not in OPTIONS|{"prevent_clipping"}})
            native_mask,colors=apply_step(after,grid,self.skin,self.landmarks,step,pose=pose,
                                          face_ctx=face_ctx,geometry=self.geometry)
            alpha_mask=native_mask if step.get("silhouette") else None
            kept=prevent_clipping(before,after) if step.get("prevent_clipping") else 0
            limits=dict(plan.get("limits",{}))
            for k,v in step.get("limits",{}).items():
                limits[k]=min(limits.get(k,v),v)
            report=color_metrics.measure(before,after,grid,blocked,self.labels,limits,colors,
                                         native_mask=native_mask,alpha_mask=alpha_mask)
            report["prevented_clipped_channels"]=kept
            self.enforce(report,step["op"])
            self.alpha_mask=alpha_mask
            self.done.append(step)
            self.grids.append(hashlib.sha256(grid).hexdigest())
            self.frame=after
            self.pixel_sha=report["pixel_sha256"]
        if proof:
            before,after,grid=self.base,self.frame,self.grid
            report=color_metrics.measure(before,after,grid,self.blocked,self.labels,plan.get("limits",{}),
                                         alpha_mask=self.alpha_mask)
            self.enforce(report,"final")
        if self.geometry:
            path=self.desk.paths[self.key][1]
            latest=face_guard.for_step(path,m14.read(path),self.desk.paths[self.key][0],self.face_bundle[2])
            check(latest==self.face_bundle[1],"瘦脸定位已变化")
            report["face_slim"]=self.geometry
        evidence=color_metrics.evidence(before,after,grid,self.desk.colors.proxy,report["review_center"])
        check(self.stamp==self.desk.layer_stamp(self.key),"source changed during render")
        return dict(id=self.key,project=self.desk.project["id"],revision=self.view["revision"],
                    recipe=self.view["recipe"],pipeline=VERSION,scope=plan["scope"],protect=plan.get("protect",[]),
                    operation="final" if proof else self.done[-1]["op"],step_count=len(self.done),
                    mask=self.view["mask"],step_grid_sha256=self.grids.copy(),metrics=report,**evidence)

    @staticmethod
    def enforce(report,name):
        failed=[key for key,passed in report["checks"].items() if not passed]
        check(not failed,name+" 未通过检查 · "+", ".join(failed))

    def write_png(self,path,metrics):
        """Publish only pixels that passed the final audit, including coverage."""
        check(metrics["passed"] and metrics["pixel_sha256"]==self.pixel_sha,"成片与审阅像素不匹配")
        Image.fromarray(self.frame).save(path,compress_level=3,icc_profile=m14.ICC)
        check(color_agent.pixel_digest(path)==self.pixel_sha,"成片回读校验未通过")
        if self.geometry:
            from face_replay import freeze
            freeze(path.parent/"face-replay",self.base,self.frame,*self.face_bundle,self.geometry,save_input=True)


def run(desk,flow,view,plan,proof,context):
    validate(plan)
    if "portrait" not in context:
        context["portrait"]=Session(desk,flow,view,plan)
        if "resume" in context:
            desk.timeline.native.restore(context["resume"],context["portrait"],plan)
    return context["portrait"].advance(plan,proof)

