"""Deterministic face-only displacement. No model execution and no global editor state."""
import hashlib
from beauty_warp import Field
import face_guard
import jaw_mesh
import jaw_shadow
from project_paths import CONFIG
import retouch_core as core
from retouch_core import check, cv2, np, number

REGISTRY=face_guard.read(CONFIG/"face_slim_v1.json")
VERSION=REGISTRY["version"]
PARAMS=REGISTRY["parameters"]
MESH_REGISTRY=dict(op="face_slim",version=jaw_mesh.VERSION,boundary="selected_jaw",
                   parameters={k:PARAMS[k] for k in ("jaw_width","left","right")},
                   model_sha256=jaw_mesh.MODEL["sha256"],
                   direction="local jaw normal, positive outward, half nominal width per side")


CURVE_REGISTRY=dict(MESH_REGISTRY,version=jaw_mesh.CURVE,
                    direction="continuous local normals, positive outward, half nominal width per side")


SHADOW_REGISTRY=dict(CURVE_REGISTRY,version=jaw_shadow.VERSION,
                     requires="frozen skin transitions and selected face/neck junction")
EXTENDED_REGISTRY=dict(SHADOW_REGISTRY,version=jaw_shadow.EXTENDED,
                       extension="adjacent broad shadow, at most 3.5% face span per end")
CURVES=(jaw_mesh.CURVE,*jaw_shadow.VERSIONS)
MESHES=(jaw_mesh.VERSION,*CURVES)


def validate_value(value,spec,key):
    number(value,*spec["range"],key)
    check(float(value/spec["step"]).is_integer(),key+" 不符合参数步长")


def validate(step):
    check(isinstance(step,dict) and step.keys()<={"op","version","adjust","strokes","boundary"}
          and step.get("op")=="face_slim" and step.get("version") in (VERSION,*MESHES),
          "invalid face_slim version or options")
    if step["version"] in MESHES:
        check("boundary" in step,"网格下颌需要明确保存的交界选区")
    adjust=step.get("adjust",{})
    check(isinstance(adjust,dict) and adjust.keys()<=PARAMS.keys(),"unknown face_slim parameter")
    for k,v in adjust.items():
        validate_value(v,PARAMS[k],k)
    if "boundary" in step:
        check(step["boundary"]=="selected_jaw" and adjust.keys()<={"jaw_width","left","right"}
              and "jaw_width" in adjust and "strokes" not in step,"选定下颌交界仅支持下颌宽度和左右权重")
    strokes=step.get("strokes",[])
    check(isinstance(strokes,list) and len(strokes)<=16 and ("adjust" in step or strokes),"需要瘦脸参数或最多 16 条笔迹")
    total=0
    for s in strokes:
        check(isinstance(s,dict) and set(s)=={"kind","path","radius","strength","feather"}
              and s["kind"] in REGISTRY["brush"]["kinds"],"液化笔字段错误")
        for key in ("radius","strength","feather"):
            validate_value(s[key],REGISTRY["brush"][key],key)
        check(isinstance(s["path"],list) and len(s["path"])>=1+(s["kind"]=="push"),"笔迹过短")
        total+=len(s["path"])
        check(total<=64,"最多 64 个笔迹点")
        for point in s["path"]:
            core.point(point,"stroke")


def brushes(view,shape,strokes,field):
    """Freeze all passes together. Push segments refer to the same original."""
    mask=view["mask"]
    l,t,r,b=view["box"]
    extent=np.array(shape[1::-1])-1
    for stroke in sorted(strokes,key=lambda s:s["kind"]=="freeze"):
        strength=stroke["strength"]/100
        if not strength:
            continue
        radius=stroke["radius"]*.01*view["span"]
        feather=stroke["feather"]/100
        path=np.asarray(stroke["path"])*extent-[l,t]
        if stroke["kind"]=="freeze":
            line=np.ones_like(mask)
            points=np.rint(path).astype(np.int32)
            for start,end in zip(points,np.vstack((points[1:],points[-1]))):
                cv2.line(line,start,end,0,1,cv2.LINE_8)
            distance=cv2.distanceTransform(line,cv2.DIST_L2,5)
            fade=np.clip((1-distance/radius)/feather,0,1)
            weights=np.rint(255*(1-strength*fade*fade*(3-2*fade))).astype(np.uint8)
            np.minimum(mask,weights,out=mask)
            continue
        x,y=np.rint(path).astype(int).T
        check((x>=0).all() and (x<r-l).all() and (y>=0).all() and (y<b-t).all()
              and (mask[y,x]>0).all(),"推移笔超出可用皮肤")
        delta=-np.diff(path,axis=0)*strength
        check(0<np.linalg.norm(delta,axis=1).sum()<=.15*radius,"推移路程需在笔刷半径的 15% 以内")
        for end,shift in zip(path[1:],delta):
            field.add("push",end,np.array([1.,0.]),radius,radius,shift=shift,plateau=1-feather)


def locate(view,i):
    """Find usable skin just inside a contour anchor. Never cross a wide occluder."""
    p=view["points"]
    v=p[30]-p[i]
    span=view["span"]
    check(np.linalg.norm(v)>.12*span,"轮廓定位异常")
    ray=p[i]+np.linspace(0,.14,29)[:,None]*v*(span/np.linalg.norm(v))
    x,y=np.rint(ray).astype(int).T
    h,w=view["mask"].shape
    check((x>=0).all() and (x<w).all() and (y>=0).all() and (y<h).all(),"轮廓超出人脸区域")
    ok=view["mask"][y,x]>=250
    starts=np.flatnonzero(ok[:-4]&ok[1:-3]&ok[2:-2]&ok[3:-1]&ok[4:])
    check(len(starts)>0 and starts[0]<=22,f"轮廓点 {i} 遮挡或保护过多，请检查蒙版")
    return ray[min(28,starts[0]+5)]


class CurveField:
    """Bounded, per-side interpolation of inverse translations on the same source ROI."""
    def __init__(self):
        self.zones=[]

    def displace(self,xx,yy,clearance):
        h,w=xx.shape
        for points,normals,shift,radius in self.zones:
            l,t=np.maximum(0,np.floor(points.min(0)-radius).astype(int))
            r,b=np.minimum([w,h],np.ceil(points.max(0)+radius+1).astype(int))
            x,y=xx[t:b,l:r],yy[t:b,l:r]
            total=np.zeros_like(x)
            dx,dy=np.zeros_like(x),np.zeros_like(x)
            for center,normal in zip(points,normals):
                r2=((x-float(center[0]))**2+(y-float(center[1]))**2)/float(radius**2)
                weight=np.maximum(0,1-r2)**3
                total+=weight
                dx+=weight*float(normal[0])
                dy+=weight*float(normal[1])
            # Smoothly remove support when the last compact kernel fades out.
            a=np.minimum(total/(.5*len(points)),1)
            gain=float(shift)*a*a*(3-2*a)/np.maximum(total,1e-8)
            if clearance is not None:
                # One envelope per side so adjusting one side cannot change the other.
                gain*=np.tanh(clearance[t:b,l:r]/abs(shift))
            x+=dx*gain
            y+=dy*gain


def curve_field(view,frame,ctx,adjust):
    field=CurveField()
    marks=[]
    span=view["span"]
    for side,index in (("right",6),("left",10)):
        shift=adjust["jaw_width"]*.005*span*adjust.get(side,100)/100
        if not shift:
            continue
        pts,normals=jaw_mesh.locate(view,frame,ctx,index,curve=True)
        radius=.19*span
        if field.zones:
            prior=field.zones[0][0]
            check(np.linalg.norm(pts[:,None]-prior,axis=2).min()>2*radius,"下颌两侧范围重叠")
        field.zones.append((pts,normals,shift,radius))
        marks.extend(("jaw_width",index,p) for p in pts)
    if marks:
        # An unrelated island in a hand-painted selection must remain fixed.
        mask=view["mask"]
        _,labels=cv2.connectedComponents((mask>0).astype(np.uint8),connectivity=4)
        keep=[]
        for points,_,_,_ in field.zones:
            x,y=np.rint(points).astype(int).T
            ids=np.unique(labels[y,x])
            check(len(ids)==1 and ids[0]!=0,"下颌控制点跨越保护区")
            keep.append(ids[0])
        mask[~np.isin(labels,keep)]=0
    return field,marks


def field_for(view,adjust,contact=False,*,mesh_input=None):
    axis,span=view["axis"],view["span"]
    field=Field(view["mask"].shape,values={"jaw_width":0})
    marks=[]
    for side,index,sign in (("right",0,-1),("left",16,1)):
        weight=adjust.get(side,100)/100
        for key,i in (("face_width",3),("jaw_width",5),("cheekbone_height",3)):
            value=adjust.get(key,0)*weight/100
            if not value:
                continue
            anchor=abs(index-(6 if contact else i))
            if mesh_input is not None:
                center,normal=jaw_mesh.locate(view,*mesh_input,anchor)
                field.add(key,center,normal,.19*span,.205*span,shift=(value*.5*span,0))
                marks.append((key,anchor,center))
                continue
            center=view["points"][anchor] if contact else locate(view,anchor)
            shift=(0,value*span) if key=="cheekbone_height" else (-sign*.5*span*value,0)
            field.add(key,center,axis,.205*span,.19*span,shift=shift)
            marks.append((key,anchor,center))
    if adjust.get("chin_length"):
        center=locate(view,8)
        field.add("chin_length",center,axis,.22*span,.16*span,
                  shift=(0,-span*adjust["chin_length"]/100))
        marks.append(("chin_length",8,center))
    return field,marks


def render(frame,grid,ctx,step,*,tile=None,influence=None):
    validate(step)
    contact="boundary" in step
    shadow=step["adjust"] if step["version"] in jaw_shadow.VERSIONS else None
    view=face_guard.perceive(frame,grid,ctx,contact,shadow=shadow,
                             extend=step["version"]==jaw_shadow.EXTENDED)
    use_mesh=step["version"] in MESHES
    curve=step["version"] in CURVES
    if curve:
        field,marks=curve_field(view,frame,ctx,step["adjust"])
    else:
        field,marks=field_for(view,step.get("adjust",{}),contact,mesh_input=(frame,ctx) if use_mesh else None)
    brushes(view,frame.shape,step.get("strokes",[]),field)
    mask=view["mask"]
    l,t,r,b=view["box"]
    src=frame[t:b,l:r]
    h,w=mask.shape
    check(h>=3 and w>=3,"轮廓区域太小")
    yy,xx=np.indices((h,w),np.float32)
    u,v=xx.copy(),yy.copy()

    # Compute protection and Jacobian in global ROI coordinates before slicing.
    footprint=cv2.erode((mask>0).astype(np.uint8),np.ones((3,3),np.uint8))
    dist=cv2.distanceTransform(footprint,cv2.DIST_L2,5)
    if curve:
        d=np.maximum(dist-1,0)
        scale=max(1.,.004*view["span"])
        clearance=.39*(np.sqrt(d*d+scale**2)-scale)
        field.displace(u,v,clearance)
        gain=mask.astype(np.float32)/255
    else:
        field.displace(u,v,1)
        reach=float(cv2.magnitude(u-xx,v-yy).max())
        gain=np.clip((dist-1)/max(3.8*reach,view["span"]*.024),0,1)
        gain*=gain*(3-2*gain)
        gain*=mask.astype(np.float32)/255
    if influence is not None:
        check(curve and contact,"控制点权重仅用于下颌曲线预览")
        influence.attenuate(gain,view["box"])
    u=xx+(u-xx)*gain
    v=yy+(v-yy)*gain
    du,dv=u-xx,v-yy
    motion=cv2.magnitude(du,dv)
    check(u.min()>=0 and u.max()<=w-1 and v.min()>=0 and v.max()<=h-1,"轮廓采样越界")
    sampled=cv2.remap(footprint,u,v,cv2.INTER_NEAREST)
    check(not np.any((motion>0)&(sampled==0)),"位移触及保护区或透明边缘")
    uy,ux=np.gradient(u)
    vy,vx=np.gradient(v)
    det=ux*vy-uy*vx
    shear=np.abs(uy+vx)
    check(det.min()>.52 and det.max()<1.55 and shear.max()<.55,"轮廓局部压缩或剪切过大，停止输出")
    controls=[]
    for key,i,center in marks:
        x,y=np.rint(center).astype(int)
        pinned=influence is not None and mask[y,x]>0 and gain[y,x]==0
        if contact and not pinned:
            check(motion[y,x]>=.03125,f"选区未覆盖可移动的下颌轮廓点 {i}")
        controls.append(dict(parameter=key,index=i,xy=(center+[l,t]).round(3).tolist(),
                             inverse_px=[round(float(du[y,x]),4),round(float(dv[y,x]),4)]))
    px,py=np.rint(view["points"][:17]).astype(int).T
    stats=dict(version=step["version"],review="待确认",controls=controls,
               contour_inverse_px=np.stack((du[py,px],dv[py,px]),axis=1).astype(float).round(4).tolist(),
               boundary=step.get("boundary","inner"),
               max_motion_px=round(float(motion.max()),4),min_det=round(float(det.min()),5),
               max_det=round(float(det.max()),5),max_shear=round(float(shear.max()),5),
               mask_sha256=hashlib.sha256(mask).hexdigest(),models=ctx["models"],box=view["box"])
    if use_mesh:
        stats["models"]=dict(ctx["models"],mesh=jaw_mesh.MODEL["sha256"])
    if field.zones:
        check(motion.max()>=.03125,"轮廓不可移动，已停止输出")
    result=src.copy()
    length=tile or core.TILE
    check(type(length) is int and length>=1,"invalid tile size")
    for y in range(0,h,length):
        for x in range(0,w,length):
            section=np.s_[y:y+length,x:x+length]
            if not motion[section].any():
                continue
            result[section]=core.sample(src,u[section],v[section])
    changed=np.any(result!=src,axis=2)
    stats["fine_edges_changed"]=int(np.count_nonzero(changed&view["edges"]))
    if shadow is not None:
        stats["shadow_reclassified"]=int(view["released"].sum())
        stats["shadow_changed"]=int(np.count_nonzero(changed&view["released"]))
    check(not (changed&(mask==0)).any() and not stats["fine_edges_changed"],"保护区发生变化")
    if frame.shape[2]==4:
        check(np.array_equal(result[...,3],src[...,3]),"透明度发生变化")
    stats["changed"]=int(changed.sum())
    stats["new_clipped"]=int(np.count_nonzero(np.any((result[...,:3]!=src[...,:3])&
                                      ((result[...,:3]==0)|(result[...,:3]==core.maximum(result))),axis=2)))
    if shadow is not None:
        check(not stats["new_clipped"],f"下颌变形新增 {stats['new_clipped']} 个通道触及极值的像素，停止输出")
    if influence is not None:
        influence.capture(motion,view["box"])
    src[:]=result
    return stats
