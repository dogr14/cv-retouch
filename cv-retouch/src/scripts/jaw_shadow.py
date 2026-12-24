"""Opt-in classification of a shadow crossing a selected face/neck junction."""
import numpy as np
import cv2

from region_grade import LABELS
from retouch_core import check

VERSION="face_slim/4"
EXTENDED="face_slim/5"
VERSIONS=(VERSION,EXTENDED)
COUNT=256


def rays(ctx,index,span):
    """Sample uniformly within each of the same four segments used in jaw_mesh."""
    oval=np.asarray(ctx["mesh"]["oval"],float)
    check(oval.shape==(21,2) and np.isfinite(oval).all(),"下颌网格缺失")
    line=oval[5:10] if index==6 else oval[11:16]
    delta=np.diff(line,axis=0)
    sizes=np.linalg.norm(delta,axis=1)
    check(sizes.min()>.01*span and sizes.max()<.2*span,"下颌轮廓定位异常")
    unit=delta/sizes[:,None]
    tangents=np.vstack((unit[0],(unit[:-1]+unit[1:])/2,unit[-1]))
    k=np.arange(COUNT)*4/COUNT
    def blend(values):
        return np.column_stack([np.interp(k,np.arange(5),v) for v in values.T])
    normal=blend(tangents)[:,::-1]*[1,-1]
    length=np.linalg.norm(normal,axis=1)
    check(length.min()>.85,"下颌轮廓方向突变")
    return blend(line),normal/length[:,None]


def freeze(ctx,labels,*,profile_depth=None):
    """Keep the semantic test as two small strings for model-free replay."""
    size=np.array([ctx["source"]["width"],ctx["source"]["height"]])
    p=np.array(ctx["points"])*(size-1)
    span=np.linalg.norm(p[16]-p[0])
    check(labels.shape==(1024,1024),"分割尺寸不匹配")
    crossing={}
    for index in (6,10):
        points,normals=rays(ctx,index,span)
        # Legacy maps include the half-grid diagonal. Local parsing tests
        # the same endpoints as the corresponding native luminance profile.
        depth=max(5,round(profile_depth*span)) if profile_depth else .04*span+.5*np.linalg.norm(size/1024)
        paths=points[:,None]+normals[:,None]*np.linspace(-1,1,33)[:,None]*depth
        x,y=np.moveaxis(np.floor((paths+.5)*1024/size).astype(int),-1,0)
        inside=((x>=0)&(y>=0)&(x<1024)&(y<1024)).all(1)
        values=labels[y.clip(0,1023),x.clip(0,1023)]
        face=values==LABELS.index("face_skin")
        neck=values==LABELS.index("body_skin")
        ok=inside&neck[:,0]&face[:,-1]&(face|neck).all(1)
        ok&=~(face[:,:-1]&neck[:,1:]).any(1)
        crossing[str(index)]=np.packbits(ok).tobytes().hex()
    return dict(ctx,skin_crossings=crossing)


def shadow_profiles(samples):
    """Accept a sustained neck-to-face rise, reject ridges and abrupt color changes."""
    values=samples.astype(np.float32)
    gray=cv2.cvtColor(values,cv2.COLOR_RGB2GRAY)
    smooth=cv2.GaussianBlur(gray,(5,3),1)
    mid=gray.shape[1]//2
    dark=values[:,:3].mean(axis=1)
    light=values[:,-3:].mean(axis=1)
    rise=light-dark
    # Demand evidence in all three channels. Bright, nearly neutral strands
    # and saturated speculars do not qualify.
    ok=(rise.min(1)>=12)&(np.ptp(rise,axis=1)<55)
    ok&=(np.ptp(light,axis=1)>20)&(np.ptp(dark,axis=1)>15)
    ok&=(smooth[:,mid+mid//2]-smooth[:,mid-mid//2]>=14)
    reversal=(np.maximum.accumulate(smooth,axis=1)-smooth).max(1)
    ok&=reversal<=8
    ok&=(np.maximum.accumulate(gray,axis=1)-gray).max(1)<=15
    ok&=np.abs(np.diff(gray,axis=1)).max(1)<.35*(smooth[:,-1]-smooth[:,0])
    return ok


def broad_dip(samples):
    """A shallow neck-side trough followed by an uninterrupted skin rise."""
    values=samples.astype(np.float32)
    gray=cv2.cvtColor(values,cv2.COLOR_RGB2GRAY)
    mid=gray.shape[1]//2
    start=mid//3
    stop=mid
    rows=np.arange(len(gray))
    trough=start+gray[:,start:stop].argmin(1)
    base=gray[rows,trough]
    depth=gray[:,:start].mean(1)-base
    rise=gray[:,-3:].mean(1)-base
    ok=(depth>0)&(depth<.45*rise)&(trough>=mid//2)&(trough<=.85*mid)
    # Require contiguous support around the minimum, not a single dark hair.
    outside=gray>=base[:,None]+.5*depth[:,None]
    pos=np.arange(gray.shape[1])
    left=np.where(outside&(pos<trough[:,None]),pos,-1).max(1)
    right=np.where(outside&(pos>trough[:,None]),pos,len(pos)).min(1)
    ok&=(right-left-1>=max(5,round(.2*mid)))&(left>=0)&(right<=mid)
    ok&=np.abs(np.diff(gray,axis=1)).max(1)<.24*rise
    ok&=(np.ptp(values[rows,trough],axis=1)>15)
    ok&=(values[:,-3:].mean(1)-values[:,:3].mean(1)).min(1)>=12
    # Test all later samples with the same v4 checks.
    tail=values[rows[:,None],np.maximum(pos,trough[:,None])]
    return ok&shadow_profiles(tail)


def extend_runs(valid,eligible,points,span):
    """Only extend established runs. Never cross an invalid ray or join two runs."""
    result=valid.copy()
    ids=np.flatnonzero(valid)
    for run in np.split(ids,np.flatnonzero(np.diff(ids)>1)+1):
        if len(run)<3 or np.linalg.norm(points[run[0]]-points[run[-1]])<.035*span:
            continue
        for start,direction in ((run[0],-1),(run[-1],1)):
            distance=0.
            i=start+direction
            while 0<=i<len(valid) and eligible[i] and not valid[i]:
                distance+=np.linalg.norm(points[i]-points[i-direction])
                if distance>.035*span:
                    break
                ahead=i+direction
                if 0<=ahead<len(valid) and result[ahead]:
                    break
                result[i]=True
                i=ahead
    return result


def classify(rgb,mask,ctx,span,origin,adjust,*,extend=False):
    """Return only the narrow corroborated band. Existing exclusions win."""
    band=_band(rgb,mask,ctx,span,origin,adjust,.029,extend)
    if extend and "detail_crossings" in ctx:
        # The short profile has its own semantic, visibility and continuity tests.
        narrow=dict(ctx,skin_crossings=ctx["detail_crossings"])
        band|=_band(rgb,mask,narrow,span,origin,adjust,.023,False)
    return band


def _band(rgb,mask,ctx,span,origin,adjust,depth,extend):
    radius=max(5,round(depth*span))
    band=np.zeros_like(mask)
    for index,side in ((6,"right"),(10,"left")):
        if not adjust.get(side,100) or not adjust["jaw_width"]:
            continue
        token=ctx.get("skin_crossings",{}).get(str(index))
        check(isinstance(token,str) and len(token)==COUNT//4,"缺少冻结的面颈分区证据")
        semantic=np.unpackbits(np.frombuffer(bytes.fromhex(token),np.uint8)).astype(bool)
        points,normals=rays(ctx,index,span)
        path=(points[:,None]-origin+normals[:,None]*np.arange(-radius,radius+1)[:,None]).astype(np.float32)
        samples=cv2.remap(rgb,path,None,cv2.INTER_LINEAR)
        available=cv2.remap(mask,path,None,cv2.INTER_LINEAR)
        safe=semantic&(available>=250).all(1)
        valid=safe&shadow_profiles(samples)
        if extend:
            valid=extend_runs(valid,safe&broad_dip(samples),points,span)
        # Only contiguous, same-polarity rays can open a band. Do not bridge gaps.
        ids=np.flatnonzero(valid)
        for run in np.split(ids,np.flatnonzero(np.diff(ids)>1)+1):
            if len(run)<3 or np.linalg.norm(points[run[0]]-points[run[-1]])<.035*span:
                continue
            strip=np.concatenate((path[run,0],path[run[::-1],-1]))
            cv2.fillPoly(band,[np.rint(strip).astype(np.int32)],255)
    return (band!=0)&(mask>=250)
