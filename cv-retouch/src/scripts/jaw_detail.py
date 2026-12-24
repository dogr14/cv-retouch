"""Head-aligned local parsing and native-resolution jaw protections. No runtime downloads."""
import hashlib
import json
import cv2
import numpy as np

from project_paths import CONFIG, MODELS
from retouch_core import check
from segment_gpu import run_gpu, predict, LABELS

CLASSES=("background","skin","l_brow","r_brow","l_eye","r_eye","glasses","l_ear","r_ear",
         "earring","nose","mouth","u_lip","l_lip","neck","necklace","cloth","hair","hat")


def transform(ctx, scale=2.1):
    size=np.array([ctx["source"]["width"],ctx["source"]["height"]])
    p=np.asarray(ctx["points"],float)
    check(ctx["mode"]=="detail" and p.shape==(68,2) and np.isfinite(p).all()
          and (p>=0).all() and (p<=1).all(),"invalid facial landmarks")
    p=p*(size-1)
    span=float(np.linalg.norm(p[16]-p[0]))
    check(120<=span<=max(size),"invalid face scale")
    x=(p[16]-p[0])/span
    axes=np.stack([x,[-x[1],x[0]]])
    center=(p[0]+p[16])/2+.1*span*axes[1]
    mat=axes*(512/(scale*span))
    return np.column_stack([mat,255.5-mat@center]),span


def research_parser(rgb,gpu):
    model=json.loads((CONFIG/"face_parse_19.json").read_text(encoding="utf-8-sig"))
    path=MODELS/model["local_file"]
    check(path.is_file(),"缺少本地研究模型，请选 zoom6 或检查 face_parse_19.json")
    blob=path.read_bytes()
    check(hashlib.sha256(blob).hexdigest()==model["sha256"],"face parser hash mismatch")
    rgb=rgb.astype(np.float32)
    rgb=(rgb/255-np.float32([.485,.456,.406]))/np.float32([.229,.224,.225])
    feed={"input":np.ascontiguousarray(rgb.transpose(2,0,1)[None])}
    outputs,info=run_gpu(blob,feed,gpu,{"batch_size":1},reuse=True)
    logits=outputs[0][0]
    check(logits.shape==(19,512,512) and np.isfinite(logits).all(),"invalid parser output")
    scores=np.exp(logits-logits.max(axis=0))
    scores/=scores.sum(axis=0)
    relevant=np.stack([scores[CLASSES.index(k)] for k in ("skin","neck","hair")],axis=2)
    return relevant,dict(info,model_sha256=model["sha256"])


def project(relevant,mat,size):
    """Resample probabilities at the source centres of the frozen 1024 grid."""
    size=np.asarray(size,float)
    scale=size/1024
    mapping=mat.copy()
    mapping[:,:2]*=scale
    mapping[:,2]+=mat[:,:2]@((scale-1)/2)
    return cv2.warpAffine(relevant,mapping,(1024,1024),flags=cv2.WARP_INVERSE_MAP|cv2.INTER_LINEAR)


def refine(labels,probs):
    """Only divide existing skin into face/neck. No background, hair or clothing may enter."""
    check(labels.shape==(1024,1024) and probs.shape==(1024,1024,3),"invalid parser grid")
    skin,neck,hair=cv2.split(probs)
    f,n=LABELS.index("face_skin"),LABELS.index("body_skin")
    allowed=(labels==f)|(labels==n)
    usable=allowed & (skin+neck>=.72) & (hair<.12)
    check(np.count_nonzero(usable & (skin>.75) & (labels==f))>=64,"face parser lacks corroboration")
    out=labels.copy()
    out[allowed & ~usable]=LABELS.index("background")
    out[usable]=np.where(skin[usable]>=neck[usable],f,n)
    out[allowed & (hair>=.12)]=LABELS.index("hair")
    return out


def native_guards(frame,ctx,span):
    """Find bright or dark strands around the jaw before downsampling. Retain thin features."""
    h,w=frame.shape[:2]
    oval=np.asarray(ctx["mesh"]["oval"],float)[5:16]
    lo=np.maximum(0,np.floor(oval.min(0)-.15*span).astype(int))
    hi=np.minimum([w,h],np.ceil(oval.max(0)+.15*span).astype(int))
    check((hi>lo).all() and np.prod(hi-lo)<=16000000,"invalid jaw crop")
    l,t=lo
    r,b=hi
    rgb=frame[t:b,l:r,:3]
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    radius=max(3,round(.008*span))
    kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*radius+1,)*2)
    residual=np.maximum(cv2.morphologyEx(gray,cv2.MORPH_TOPHAT,kernel),
                        cv2.morphologyEx(gray,cv2.MORPH_BLACKHAT,kernel))
    neutral=(rgb.min(axis=2)>150)&(np.ptp(rgb,axis=2)<32)
    _,ids,stats,_=cv2.connectedComponentsWithStats(((residual>24)|neutral).astype(np.uint8))
    keep=stats[:,2:4].max(axis=1)>=max(8,.012*span)
    keep[0]=False
    y,x=np.nonzero(keep[ids])
    guard=np.zeros((1024,1024),np.uint8)
    guard[((y+t+.5)*1024/h).astype(int),((x+l+.5)*1024/w).astype(int)]=1
    rx,ry=np.ceil(.016*span*1024/np.array([w,h])).astype(int)
    return cv2.dilate(guard,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*int(rx)+1,2*int(ry)+1)))>0


def prepare(frame,labels,ctx,parser="zoom6",gpu="RTX 2060"):
    check(parser in ("zoom6","face19"),"unknown local parser")
    mat,span=transform(ctx)
    check(frame.shape[:2]==(ctx["source"]["height"],ctx["source"]["width"]),"input resolution mismatch")
    patch=cv2.warpAffine(frame,mat,(512,512),flags=cv2.INTER_LINEAR,borderValue=(128,128,128,255))
    rgb=patch[:,:,:3]
    if patch.shape[2]==4:
        rgb=np.rint(128+(rgb.astype(np.float32)-128)*(patch[:,:,3:4]/255)).astype(np.uint8)
    if parser=="face19":
        scores,info=research_parser(rgb,gpu)
    else:
        pred,info=predict(rgb,gpu,scores=True)
        channels=[LABELS.index(k) for k in ("face_skin","body_skin","hair")]
        scores=cv2.resize(pred,(512,512))[:,:,channels]
    info=dict(info,parser=parser,span=span,source_to_patch=mat.tolist())
    probs=project(scores,mat,frame.shape[1::-1])
    detail=refine(labels,probs)
    guard=native_guards(frame,ctx,info["span"])
    info.update(native_guard_cells=int(guard.sum()),reclassified=int((labels!=detail).sum()))
    return detail,guard,info
