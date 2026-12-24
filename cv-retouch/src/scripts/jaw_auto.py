"""Experimental, preview-only face/neck junction proposals. No fallback to whole-face edits."""
import cv2
import numpy as np

import face_guard
import face_slim
import jaw_mesh
import jaw_shadow
from retouch_core import check
from region_grade import grid_indices, LABELS

SIDES = {"right":6, "left":10}


def step_for(side, width):
    check(side in SIDES and type(width) in (float,int) and -3 <= width < 0, "invalid side or width")
    adjust = dict(jaw_width=width, left=100 if side=="left" else 0, right=100 if side=="right" else 0)
    step = dict(op="face_slim",version=jaw_shadow.EXTENDED,boundary="selected_jaw",adjust=adjust)
    face_slim.validate(step)
    return step


def corridor(ctx, side, labels, *, manual=None, blocked=None, detail_guard=None):
    """Build an anisotropic grid band from continuous, neck-to-face semantic crossings."""
    check(ctx["mode"]=="detail", "侧脸或面部定位不可靠")
    index = SIDES[side]
    size = np.array([ctx["source"]["width"],ctx["source"]["height"]])
    p = np.asarray(ctx["points"])*(size-1)
    span = np.linalg.norm(p[16]-p[0])
    check(np.isfinite(span) and 120 <= span <= max(size), "invalid face span")
    points, normals = jaw_shadow.rays(ctx,index,span)
    valid = np.unpackbits(np.frombuffer(bytes.fromhex(ctx["skin_crossings"][str(index)]),np.uint8)).astype(bool)
    valid &= np.linalg.norm(points-p[index],axis=1) < .13*span
    check(np.all((points>=0)&(points<size)), "jaw outside image")
    grid = np.zeros((1024,1024),np.uint8)
    # Consecutive rays form strips. Never draw a polygon across a gap.
    edges = np.flatnonzero(np.diff(np.r_[False,valid,False])).reshape(-1,2)
    count = 0
    for a,b in edges:
        if b-a < 8 or np.linalg.norm(points[b-1]-points[a]) < .025*span:
            continue
        count += b-a
        offset = .05*span*normals[a:b]
        poly = np.vstack((points[a:b]+offset,(points[a:b]-offset)[::-1]))
        cv2.fillPoly(grid,[np.floor((poly+.5)*1024/size).astype(np.int32)],255)
    check(count>0, "没有连续的面颈语义交界")
    # Loose strands can extend well beyond the parser's dense hair class.
    # Expand in source coordinates so a portrait grid cannot distort the guard.
    hair=(labels==LABELS.index("hair")).astype(np.uint8)
    if hair.any():
        margin=.14 if detail_guard is None else .012
        rx,ry=np.ceil(margin*span*1024/size).astype(int)
        kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*int(rx)+1,2*int(ry)+1))
        grid[cv2.dilate(hair,kernel)>0]=0
    if detail_guard is not None:
        check(detail_guard.shape==grid.shape and detail_guard.dtype==bool,"invalid detail guard")
        grid[detail_guard]=0
    if manual is not None:
        check(manual.shape==grid.shape and manual.dtype==np.uint8, "invalid manual mask")
        np.minimum(grid,manual,out=grid)
    if blocked is not None:
        check(blocked.shape==grid.shape and blocked.dtype==bool, "invalid protection mask")
        grid[blocked]=0
    return face_guard.face_grid(labels,grid,True),int(count)


def track(before, after, points, normals):
    """Measure image motion along fixed inward normals, ignoring ambiguous or clipped matches."""
    shifts=np.arange(-10,10.01,.25)
    y,x=np.mgrid[-4:5,-4:5]
    patches=points[:,None,:]+np.stack((x,y),axis=2).reshape(-1,2)
    probes=patches[:,None]+normals[:,None,None,:]*shifts[None,:,None,None]
    size=np.array(before.shape[1::-1])
    valid=((probes>=0)&(probes<size-1)).all(axis=(1,2,3))
    def sample(frame,path):
        return cv2.remap(frame,path.astype(np.float32),None,cv2.INTER_LINEAR)[...,:3].astype(np.float32)
    ref=sample(before,patches)
    diff=sample(after,probes.reshape(-1,81,2)).reshape(len(points),len(shifts),81,3)-ref[:,None]
    loss=np.mean(diff**2,axis=(2,3))
    best=shifts[loss.argmin(axis=1)]
    valid &= (np.abs(best)<10)&(ref.std(axis=1).max(axis=1)>=2)
    other=np.where(np.abs(shifts-best[:,None])>=1,loss,np.inf).min(axis=1)
    valid &= other>loss.min(axis=1)*1.2+0.1
    return [float(s) if ok else None for ok,s in zip(valid,best)]


def preview(frame, labels, ctx, side, width=-2, *, manual=None, blocked=None, detail=None, influence=None):
    step=step_for(side,width)
    check(ctx["mode"]=="detail","侧脸或面部定位不可靠")
    original=labels
    guard=None
    if detail is not None:
        labels,guard,info=detail
    ctx=jaw_shadow.freeze(ctx,labels,profile_depth=.029 if detail is not None else None)
    if detail is not None:
        ctx["detail_crossings"]=jaw_shadow.freeze(ctx,labels,profile_depth=.023)["skin_crossings"]
    grid,count=corridor(ctx,side,labels,manual=manual,blocked=blocked,detail_guard=guard)
    if detail is not None:
        skin=np.isin(original,[LABELS.index("face_skin"),LABELS.index("body_skin")])
        check(not grid[~skin].any(),"original skin mask mismatch")
    view=face_guard.perceive(frame,grid,ctx,True,shadow=step["adjust"],extend=True)
    pts,normals=jaw_mesh.locate(view,frame,ctx,SIDES[side],curve=True)
    l,t,r,b=view["box"]
    after=frame.copy()
    stats=face_slim.render(after,grid,ctx,step,influence=influence)
    a,z=frame[t:b,l:r],after[t:b,l:r]
    changed=np.any(a!=z,axis=2)
    h,w=frame.shape[:2]
    active=grid[np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))]>0
    check(not (changed & ~active).any() and changed.any(),"变形越界或未生效")
    shifts=track(a,z,pts,normals)
    measured=[x for x in shifts if x is not None]
    check(len(measured)*2>len(shifts) and np.median(measured)>=.5 and min(measured)>=-.25,
          "无法确认下颌纹理连续内移")
    rays,axes=jaw_shadow.rays(ctx,SIDES[side],view["span"])
    ids=np.linspace(0,len(rays)-1,33).round().astype(int)
    full=track(a,z,rays[ids]-[l,t],axes[ids])
    inward=np.array([x is not None and x>=.5 for x in full])
    runs=np.flatnonzero(np.diff(np.r_[False,inward,False])).reshape(-1,2)
    longest=max((int(b-a) for a,b in runs),default=0)
    check(longest>=3,"整段网格未测到连续内移")
    report=dict(side=side,step=step,source="assisted" if manual is not None else "automatic",
                mesh_texture_px=full,mesh_inward=int(inward.sum()),longest_inward=longest,
                crossing_samples=count,changed=int(changed.sum()),geometry=stats,
                texture_px=shifts,median_px=float(np.median(measured)),state="review")
    if detail is not None:
        report["parser"]=info
    return after,grid,report
