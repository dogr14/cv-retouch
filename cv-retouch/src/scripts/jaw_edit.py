"""Bound, preview-only edits. Coordinates are pixel centres in the oriented source."""
import hashlib
import json

import numpy as np

import jaw_shadow
from region_grade import grid_indices
from retouch_core import check


def _section(side):
    check(side in ("left","right"),"invalid side")
    return slice(5,10) if side=="right" else slice(11,16)


def _normals(points):
    delta=np.diff(points,axis=0)
    lengths=np.linalg.norm(delta,axis=1)
    check(lengths.min()>0,"下颌控制点重叠")
    unit=delta/lengths[:,None]
    tangent=np.vstack([unit[0],unit[:-1]+unit[1:],unit[-1]])
    return tangent[:,::-1]*[1,-1]/np.linalg.norm(tangent,axis=1)[:,None]


def draft(frame,ctx,binding):
    side=binding["side"]
    size=np.asarray(frame.shape[1::-1])
    p=np.asarray(ctx["points"],float)*(size-1)
    span=float(np.linalg.norm(p[16]-p[0]))
    check(120<=span<=size.max(),"脸部定位异常")
    jaw_shadow.rays(ctx,6 if side=="right" else 10,span)
    points=np.array(ctx["mesh"]["oval"],float)[_section(side)]
    check(np.all((points>=0)&(points<size)),"下颌超出原图")
    # Width can vary between previews. Geometry, source and protection cannot.
    inputs={k:v for k,v in binding.items() if k!="width"}
    identity=dict(inputs,pixels=hashlib.sha256(np.ascontiguousarray(frame)).hexdigest())
    token=hashlib.sha256(json.dumps(identity,sort_keys=True,allow_nan=False).encode()).hexdigest()
    radius=span*.15
    lo=np.maximum(0,np.floor(points.min(0)-radius).astype(int))
    hi=np.minimum(size,np.ceil(points.max(0)+radius).astype(int))
    check(np.prod(hi-lo)<=8000000,"下颌裁片过大")
    return dict(schema="jaw-curve/1",base=token,binding=inputs,width=binding.get("width",-2),
                side=side,crop=np.r_[lo,hi].tolist(),
                points=points.tolist(),normals=_normals(points).round(8).tolist(),
                limit_px=round(.025*span,2),offset_px=[0]*5,weights=[1]*5)


def apply(ctx,base,edit,paint=None):
    check(isinstance(edit,dict) and set(edit)==set(base),"曲线字段不完整")
    for key in base.keys()-{"weights","offset_px"}:
        check(edit[key]==base[key],"曲线与当前照片、版本、选区或方向不匹配")
    def values(key,low,high):
        data=edit[key]
        check(isinstance(data,list) and len(data)==5
              and all(type(v) in (float,int) and low<=v<=high for v in data),"无效曲线参数 "+key)
        return np.asarray(data,float)
    weights=values("weights",0,1)
    limit=base["limit_px"]
    offset=values("offset_px",-limit,limit)
    original=np.array(base["points"])
    points=original+offset[:,None]*np.array(base["normals"])
    size=np.array([ctx["source"]["width"],ctx["source"]["height"]])
    check(np.all((points>=0)&(points<size)),"控制点超出原图")
    axis=original[-1]-original[0]
    check(np.linalg.norm(axis)>1,"下颌控制点重叠")
    axis/=np.linalg.norm(axis)
    positions=(points-points[0])@axis
    check(np.diff(positions).min()>1,"曲线折返或控制点过近")
    oval=np.array(ctx["mesh"]["oval"],float)
    oval[_section(base["side"])]=points
    updated=dict(ctx,mesh=dict(ctx["mesh"],oval=oval.tolist()))
    if paint is not None:
        check(paint.shape==(1024,1024) and paint.dtype==np.uint8,"无效权重图")
    return updated,Influence(points[0],axis,positions,weights,paint,size)


class Influence:
    """Interpolate knot strengths along the ordered jaw. Capture the actual inverse motion."""
    def __init__(self,origin,axis,positions,weights,paint,size):
        self.origin,self.axis=origin,axis
        self.positions,self.weights=positions,weights
        self.motion=None
        self.paint,self.size=paint,size

    def attenuate(self,gain,box):
        l,t,r,b=box
        if self.paint is not None:
            w,h=self.size
            gain*=self.paint[np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))].astype(np.float32)/255
        if np.all(self.weights==1):
            return
        x=(np.arange(l,r)-self.origin[0])*self.axis[0]
        y=(np.arange(t,b)-self.origin[1])*self.axis[1]
        for start in range(0,len(y),128):
            s=x+y[start:start+128,None]
            knots=np.interp(s,self.positions,np.arange(5))
            i=np.minimum(knots.astype(int),3)
            a=knots-i
            gain[start:start+128]*=self.weights[i]+(self.weights[i+1]-self.weights[i])*a*a*(3-2*a)

    def capture(self,motion,box):
        self.motion=motion.copy()
        self.box=box

    def image(self,crop):
        l,t,r,b=self.box
        x,y,u,v=crop
        result=np.zeros((v-y,u-x),np.uint8)
        i,j,k,m=max(x,l),max(y,t),min(u,r),min(v,b)
        if i<k and j<m:
            peak=float(self.motion.max())
            result[j-y:m-y,i-x:k-x]=np.rint(self.motion[j-t:m-t,i-l:k-l]*(255/max(peak,1e-6))).astype(np.uint8)
        return result
