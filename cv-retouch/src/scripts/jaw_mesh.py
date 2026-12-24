"""Optional, GPU-only 478-landmark evidence for a selected jaw junction."""
from functools import lru_cache
import hashlib

from project_paths import MODELS, CONFIG
from retouch_core import check, cv2, np
from segment_gpu import run_gpu
import face_guard
import jaw_shadow

VERSION="face_slim/2"
CURVE="face_slim/3"
MODEL=face_guard.read(CONFIG/"face_mesh_478.json")
OVAL=[234,93,132,58,172,136,150,149,176,148,152,377,400,378,379,365,397,288,361,323,454]


def mesh(frame,p,weights):
    axis=p[45]-p[36]
    axis/=np.linalg.norm(axis)
    basis=np.array([axis,[-axis[1],axis[0]]])
    span=np.linalg.norm(p[16]-p[0])
    center=(p[0]+p[16])*.5+basis[1]*span*.08
    transform=basis*256/(1.55*span)
    affine=np.column_stack((transform,128-transform@center))
    rgb=cv2.warpAffine(frame,affine,(256,256))[...,:3]
    out,info=run_gpu(weights,{"input_12":np.ascontiguousarray(rgb[None],np.float32)/255},
                     "RTX 2060",{},reuse=True)
    xy=out[0].reshape(478,3)[:,:2]
    check(np.isfinite(xy).all(),"invalid mesh")
    return (xy-128)@basis*(1.55*span/256)+center,float(out[1].item()),info


@lru_cache(maxsize=4)
def _frozen(source,sha,points,weights_hash):
    from retouch import load,metadata
    check(metadata(source)[0]["sha256"]==sha,"网格与原片不匹配")
    frame=load(source,False)
    p=np.array(points)*(np.array(frame.shape[1::-1])-1)
    weights=(MODELS/MODEL["local_file"]).read_bytes()
    check(hashlib.sha256(weights).hexdigest()==weights_hash,"478 点模型哈希不匹配")
    xy,logit,_=mesh(frame,p,weights)
    check(np.isfinite(logit) and logit>0,"网格人脸存在置信度不足")
    return dict(oval=xy[OVAL].round(4).tolist(),presence_logit=logit,sha256=weights_hash)


def attach(ctx,source,step):
    if step.get("version") not in (VERSION,CURVE,*jaw_shadow.VERSIONS):
        return ctx
    check(ctx["mode"]=="detail","侧脸或遮挡导致定位不可靠，拒绝自动瘦脸")
    with (MODELS/MODEL["local_file"]).open("rb") as stream:
        sha=hashlib.file_digest(stream,"sha256").hexdigest()
    check(sha==MODEL["sha256"],"478 点模型哈希不匹配")
    points=tuple(map(tuple,ctx["points"]))
    evidence=_frozen(source,ctx["source"]["sha256"],points,sha)
    return dict(ctx,mesh=evidence)


def locate(view,frame,ctx,index,*,curve=False):
    """Pick a locally visible, continuous strip along the correct half of the oval."""
    evidence=ctx.get("mesh",{})
    check(evidence.get("sha256")==MODEL["sha256"] and evidence.get("presence_logit",0)>0,
          "缺少可信的冻结网格")
    l,t,r,b=view["box"]
    oval=np.asarray(evidence["oval"],float)-[l,t]
    check(oval.shape==(21,2) and np.isfinite(oval).all(),"网格形状异常")
    line=oval[5:10] if index==6 else oval[11:16]
    span=view["span"]
    delta=np.diff(line,axis=0)
    lengths=np.linalg.norm(delta,axis=1)
    check(lengths.min()>.01*span and lengths.max()<.2*span,"下颌网格异常")
    along=np.linspace(0,1,17,endpoint=False)
    points=(line[:-1,None,:]+delta[:,None,:]*along[:,None]).reshape(-1,2)
    normals=np.repeat(delta[:,::-1]*[1,-1]/lengths[:,None],len(along),axis=0)
    mask=view["mask"]
    dist=cv2.distanceTransform((mask>=250).astype(np.uint8),cv2.DIST_L2,5)
    from source_io import eight
    gray=cv2.cvtColor(eight(frame[t:b,l:r,:3]),cv2.COLOR_RGB2GRAY)
    blur=cv2.GaussianBlur(gray.astype(np.float32),(0,0),max(.8,.004*span))
    samples=points[:,None,:]+normals[:,None,:]*np.array([-.012,0,.012])[:,None]*span
    def probe(data):
        return cv2.remap(data,samples.astype(np.float32),None,cv2.INTER_LINEAR)
    clearance=probe(dist)[:,1]
    lum=probe(blur)
    contrast=lum[:,2]-lum[:,0]
    viable=(clearance>.014*span)&(np.abs(contrast)>=6)
    viable&=(np.linalg.norm(points-view["points"][index],axis=1)<.13*span)
    viable&=(np.sum((view["points"][30]-points)*normals,axis=1)>.1*span)
    viable&=np.prod(np.diff(lum,axis=1),axis=1)>=0
    # Reject isolated responses and changes in edge polarity.
    runs=np.convolve(viable*np.sign(contrast),np.ones(5),mode="same")
    ok=np.abs(runs)==5
    check(ok.any(),"没有连续可见的下颌交界，请检查遮挡和选区")
    check(np.all(runs[ok]==runs[ok][0]),"下颌明暗边缘方向不一致")
    i=int(np.argmax(np.where(ok,clearance,-1)))
    if not curve:
        return points[i],normals[i]
    # Never connect separate visibility runs. Only use the run containing
    # the best-supported point from v2, with at least three supported anchors.
    left=np.flatnonzero(~ok[:i])
    right=np.flatnonzero(~ok[i+1:])
    start=int(left[-1]+1) if len(left) else 0
    stop=int(i+1+right[0]) if len(right) else len(ok)
    check(stop-start>=3,"下颌交界太短，无法连续变形")
    ids=np.arange(start,stop)
    check(np.min(normals[ids]@normals[i])>.8,"下颌法线方向突变")
    # Bound cost on longer runs while retaining both ends and interior bends.
    ids=ids[np.rint(np.linspace(0,len(ids)-1,min(len(ids),9))).astype(int)]
    return points[ids],normals[ids]
