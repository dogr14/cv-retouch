"""Bounded jaw preview search. All candidates share one parser result and one reference."""
import cv2
import numpy as np

import jaw_auto
import jaw_edit
import jaw_shadow
from region_grade import LABELS
from retouch_core import check


def proposals(curve,probes):
    """Keep hand-positioned and disabled knots fixed. Width and strength never change."""
    yield curve
    if longest(probes.valid)<4:
        return
    movable=[i for i in (2,1,3,0,4) if curve["offset_px"][i]==0 and curve["weights"][i]>0]
    if not movable:
        return
    small=max(1,round(curve["limit_px"]*.10))
    seen={tuple(curve["offset_px"])}
    for indices,step in [([i],small) for i in movable]+[(movable,small*2)]:
        if not indices or step>curve["limit_px"]:
            continue
        for sign in (-1,1):
            offsets=curve["offset_px"].copy()
            for i in indices:
                offsets[i]=sign*step
            seen.add(tuple(offsets))
            yield dict(curve,offset_px=offsets)
    # Fit only supported segments. A gap or isolated hair must not steer a knot.
    fit=np.zeros(5)
    runs=np.flatnonzero(np.diff(np.r_[False,probes.valid,False])).reshape(-1,2)
    for i in movable:
        segments=[(max(a,i*8-7),min(b,i*8+8)) for a,b in runs]
        a,b=max(segments,key=lambda pair:pair[1]-pair[0])
        if b-a>=4:
            limit=curve["limit_px"]*.6
            fit[i]=np.clip(np.median(probes.start[a:b]),-limit,limit)
    for strength in (.5,1):
        offsets=curve["offset_px"].copy()
        for i in movable:
            offsets[i]=round(float(fit[i])*strength,1)
        if tuple(offsets) not in seen:
            seen.add(tuple(offsets))
            yield dict(curve,offset_px=offsets)


def longest(mask):
    starts,ends=np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape(-1,2).T
    return int(np.max(ends-starts,initial=0))


class Probes:
    """Locate a luminance rise once, along the unoptimized curve's inward normals."""
    def __init__(self,frame,ctx,curve):
        x,y,u,v=curve["crop"]
        self.crop=np.s_[y:v,x:u]
        self.before=frame[self.crop]
        span=curve["limit_px"]/.025
        rays,axes=jaw_shadow.rays(ctx,jaw_auto.SIDES[curve["side"]],span)
        ids=np.linspace(0,len(rays)-1,33).round().astype(int)
        self.axes=axes[ids]
        seeds=rays[ids]-[x,y]
        radius=max(10,min(40,round(.025*span)))
        distances=np.linspace(-radius,radius,41)
        path=seeds[:,None]+self.axes[:,None]*distances[:,None]
        self.path=path.astype(np.float32)
        self.scale=radius/20
        self.sigma=max(.8,min(2.5,.002*span))
        profile=self.sample(self.before)
        low,high=profile[:,:4].mean(1),profile[:,-4:].mean(1)
        self.threshold=(low+high)/2
        self.start,ok=self.crossing(profile)
        inside=((path>=1)&(path<[u-x-2,v-y-2])).all((1,2))
        if self.before.shape[2]==4:
            inside&=(cv2.remap(self.before[...,3],self.path,None,cv2.INTER_LINEAR)==255).all(1)
        self.valid=ok&inside&(high-low>=12)&(np.abs(self.start)<=.8*radius)
        self.points=seeds+self.start[:,None]*self.axes

    def restrict(self,size,crop,labels,detail,manual,blocked,paint):
        xy=np.floor((self.points+crop[:2]+.5)*1024/size).astype(int)
        self.valid&=((xy>=0)&(xy<1024)).all(1)
        x,y=xy.clip(0,1023).T
        skin=[LABELS.index("face_skin"),LABELS.index("body_skin")]
        self.valid&=np.isin(labels[y,x],skin)
        if detail is not None:
            refined,guard,_=detail
            self.valid&=np.isin(refined[y,x],skin)&~guard[y,x]
        if blocked is not None:
            self.valid&=~blocked[y,x]
        for mask in (manual,paint):
            if mask is not None:
                self.valid&=mask[y,x]>0

    def sample(self,crop):
        gray=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY).astype(np.float32)
        smooth=cv2.GaussianBlur(gray,(0,0),self.sigma)
        return cv2.remap(smooth,self.path,None,cv2.INTER_LINEAR)

    def crossing(self,profile):
        high=profile>=self.threshold[:,None]
        rises=~high[:,:-1]&high[:,1:]
        i=rises.argmax(axis=1)
        rows=np.arange(len(i))
        a=profile[rows,i]
        slope=profile[rows,i+1]-a
        ok=(rises.sum(1)==1)&(i>=2)&(i<38)&(slope>=.6*self.scale)
        offset=np.clip((self.threshold-a)/np.maximum(slope,1e-6),0,1)
        return (i+offset-20)*self.scale,ok

    def measure(self,after):
        crop=after[self.crop]
        end,ok=self.crossing(self.sample(crop))
        edge=end-self.start
        texture=np.array(jaw_auto.track(self.before,crop,self.points,self.axes),float)
        valid=self.valid&ok&np.isfinite(texture)&(np.abs(edge)<10)
        agree=valid&(edge>=.5)&(texture>=.5)&(np.abs(edge-texture)<=2)
        outward=valid&((edge<=-.5)|(texture<=-.5))
        return dict(measured=int(valid.sum()),inward=int(agree.sum()),longest=longest(agree),
                    outward=int(outward.sum()),indices=np.flatnonzero(agree).tolist())


def improves(row,baseline):
    """No reward for a larger displacement. Require new, continuous supporting evidence."""
    if row["outward"] or row["longest"]<4:
        return False
    if baseline is None:
        return True
    return (row["inward"]>=baseline["inward"]+2 and row["longest"]>=baseline["longest"]
            and row["measured"]>=baseline["measured"]-1
            and len(set(baseline["indices"])-set(row["indices"]))<=1)


def search(frame,labels,ctx,base,edit,*,paint=None,manual=None,blocked=None,detail=None):
    """Return diagnostics and at most one reviewed preview, without publishing any trials."""
    initial,_=jaw_edit.apply(ctx,base,edit,paint)
    probes=Probes(frame,initial,edit)
    probes.restrict(frame.shape[1::-1],edit["crop"],labels,detail,manual,blocked,paint)
    trials=[]
    decision=dict(trials=trials,selected=None,improved=False,reference_points=int(probes.valid.sum()))
    baseline=winner=best=prior=None
    for i,curve in enumerate(proposals(edit,probes)):
        row=dict(offset_px=curve["offset_px"],state="rejected")
        trials.append(row)
        try:
            adjusted,influence=jaw_edit.apply(ctx,base,curve,paint)
            after,grid,report=jaw_auto.preview(frame,labels,adjusted,curve["side"],curve["width"],
                    manual=manual,blocked=blocked,detail=detail,influence=influence)
            geom=report["geometry"]
            check(not geom["fine_edges_changed"] and not geom["new_clipped"],"变形触及保护边缘或新增极值")
            changed=np.any(after[probes.crop]!=probes.before,axis=2)
            check(np.count_nonzero(changed)==report["changed"],"变形超出曲线审阅范围")
        except ValueError as exc:
            row["reason"]=str(exc)
            continue
        row.update(probes.measure(after),peak_px=geom["max_motion_px"],state="review")
        if i==0:
            baseline=row
            prior=after[probes.crop].copy()
        elif not improves(row,baseline):
            row["reason"]="固定参考线未显示足够的连续改善"
            del after
            continue
        cost=sum(abs(a-b) for a,b in zip(curve["offset_px"],edit["offset_px"]))
        rank=(row["longest"],row["inward"],row["measured"],-cost,-row["peak_px"])
        if best is None or rank>best:
            best=rank
            winner=(curve,influence,after,grid,report)
            decision.update(selected=i,improved=i!=0)
        del after
    return decision,winner,prior if decision["improved"] else None
