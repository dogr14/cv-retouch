"""M3.4 perception adapter. Frozen RTMPose and parsing evidence, no inference in the warp."""
import hashlib
import json
from pathlib import Path

from retouch_core import check, cv2, np, number
from parts_gpu import POSE, POSE_SHA
from segment_gpu import MODEL, SHA
from region_grade import LABELS, grid_indices
import jaw_shadow

MODELS={"pose":POSE_SHA,"selfie":SHA}
FACE=LABELS.index("face_skin")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def context(path,rec):
    """Old recipes without matching confidence evidence stay usable in legacy tools."""
    report=path.parent.parent/"base"/"report.json"
    check(report.is_file(),"缺少原始定位报告，请使用精细分割版本")
    source=read(report)
    info=source.get("inference",{})
    check(source.get("source")==rec["source"] and info.get("segmentation")=="m1.7.1"
          and info.get("face_guard")==rec["mode"] and info.get("human",{}).get("model_sha256")==SHA
          and info.get("pose",{}).get("model")=="RTMPose-s WholeBody 133"
          and info["pose"].get("model_sha256",POSE_SHA)==POSE_SHA,"精细分割或人脸定位记录不匹配")
    for file,expected in ((POSE,POSE_SHA),(MODEL,SHA)):
        with file.open("rb") as stream:
            check(hashlib.file_digest(stream,"sha256").hexdigest()==expected,"定位模型版本变化")
    return dict(mode=rec["mode"],score=info.get("landmark_score"),points=rec["landmarks"],
                pose_hash_in_report="model_sha256" in info["pose"],
                models=MODELS.copy(),source=rec["source"],maps=rec["maps"])


def for_step(path,rec,source,step):
    from jaw_mesh import attach
    ctx=attach(context(path,rec),source,step)
    if step.get("version") in jaw_shadow.VERSIONS:
        from style_m11 import restore_maps
        labels,_=restore_maps(path,rec["maps"])
        ctx=jaw_shadow.freeze(ctx,labels)
    return ctx


def features(pts,size):
    mask=np.zeros((1024,1024),np.uint8)
    p=np.rint(pts/size*1024).astype(np.int32)
    span=np.linalg.norm(pts[16]-pts[0])
    for start,end in ((17,22),(22,27),(27,36),(36,42),(42,48),(48,68)):
        cv2.fillConvexPoly(mask,cv2.convexHull(p[start:end]),255)
    rx,ry=np.maximum(1,np.ceil(.055*span*1024/size)).astype(int)
    kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*rx+1,2*ry+1))
    return cv2.dilate(mask,kernel)


def face_grid(labels,requested,contact=False):
    allowed=labels==FACE
    if contact:
        neck=labels==LABELS.index("body_skin")
        check((allowed&(requested>0)).any() and (neck&(requested>0)).any(),"下颌选区需要同时包含面部与相邻皮肤")
        allowed|=neck
    return np.where(allowed,requested,0).astype(np.uint8)


def fine_edges(rgb,span):
    """Detect narrow bright/dark ridges missed by the low-res class grid."""
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    small=max(5,round(.0015*span)*2+1)
    large=max(9,round(.020*span)*2+1)
    residual=cv2.absdiff(cv2.blur(gray,(small,small)),cv2.blur(gray,(large,large)))
    _,idx,stats,_=cv2.connectedComponentsWithStats((residual>=12).astype(np.uint8))
    keep=np.maximum(stats[:,cv2.CC_STAT_WIDTH],stats[:,cv2.CC_STAT_HEIGHT])>=max(12,.015*span)
    keep[0]=False
    return keep[idx]


def perceive(frame,grid,ctx,contact=False,*,shadow=None,extend=False):
    check(ctx["mode"]=="detail","侧脸或遮挡导致定位不可靠，拒绝自动瘦脸")
    number(ctx["score"],.2,2,"人脸定位置信度不足")
    check(ctx["models"]==MODELS,"模型哈希不匹配")
    check(grid.dtype==np.uint8 and grid.shape==(1024,1024),"需要冻结的 1024 选区")
    h,w=frame.shape[:2]
    size=np.array([w,h])
    check((w,h)==(ctx["source"]["width"],ctx["source"]["height"]),"定位分辨率不符")
    p=np.asarray(ctx["points"],float)
    check(p.shape==(68,2) and np.isfinite(p).all() and (p>=0).all() and (p<=1).all(),"缺少有效 68 点")
    p=p*(size-1)
    span=float(np.linalg.norm(p[16]-p[0]))
    check(120<=span<=max(size),"脸部尺寸不足或定位异常")
    across=(p[16]-p[0])/span
    down=np.array([-across[1],across[0]])
    eyes=np.array([p[39]-p[36],p[45]-p[42]])@across
    check(.36<(p[30]-p[0])@across/span<.64 and .09*span<min(eyes) and min(eyes)>.74*max(eyes)
          and .35*span<(p[8]-p[0])@down<1.3*span and (p[8]-p[57])@down>.06*span,
          "五官比例或侧脸投影不可靠")
    # The frozen grid excludes other labels and the project protection layer.
    safe=grid.copy()
    safe[features(p,size)>0]=0
    hull=np.zeros_like(safe)
    cv2.fillConvexPoly(hull,cv2.convexHull(np.rint(p[:27]/size*1024).astype(np.int32)),255)
    if not contact:
        safe[hull==0]=0
    else:
        coverage=np.count_nonzero(grid)*(w*h/grid.size)
        check(coverage<.14*span**2,"请仅圈定可见的下颌与颈部交界")

    lo=np.maximum(0,np.floor(p[:27].min(0)-span*.05)).astype(int)
    hi=np.minimum(size,np.ceil(p[:27].max(0)+span*.05)).astype(int)
    l,t=lo
    r,b=hi
    check(max(b-t,r-l)<32767 and (b-t)*(r-l)<=16000000,"轮廓区域过大，停止输出")
    mask=safe[np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))]
    if contact:
        corridor=np.zeros_like(mask)
        cv2.polylines(corridor,[np.rint(p[5:12]-lo).astype(np.int32)],False,255,round(.20*span))
        mask[corridor==0]=0
    crop=frame[t:b,l:r]
    if frame.shape[2]==4:
        mask[crop[...,3]!=np.iinfo(crop.dtype).max]=0
    # Fine bright strands may be classified as skin. Freeze low-chroma highlights
    # attached to a mask boundary, including a guard for the sampling footprint.
    from source_io import eight
    rgb=eight(crop[...,:3])
    bright=(rgb.min(axis=2)>155)&(np.ptp(rgb,axis=2)<23)
    rim=max(2,round(span*.025))
    near=cv2.distanceTransform((mask>0).astype(np.uint8),cv2.DIST_L2,5)<rim*3
    edges=fine_edges(rgb,span)
    mask[bright&near]=0
    released=None
    if shadow is not None:
        check(contact,"阴影识别需要指定下颌交界")
        released=edges&jaw_shadow.classify(rgb,mask,ctx,span,lo,shadow,extend=extend)
        edges=edges&~released
    mask[edges]=0
    mask[[0,-1],:]=0
    mask[:,[0,-1]]=0
    margin=max(2,round(.006*span))
    mask=cv2.erode(mask,np.ones((margin*2+1,margin*2+1),np.uint8))
    return dict(box=[int(l),int(t),int(r),int(b)],points=p-lo,axis=across,span=span,mask=mask,edges=edges,
                released=released)
