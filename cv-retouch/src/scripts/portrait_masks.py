"""M1.7.1. Image-guided six-class masks for the pearl portrait pipeline."""
from retouch_core import cv2, np, check
from retouch import display
from segment_gpu import predict,LABELS
from region_grade import feather

VERSION="m1.7.1"
SIZE=1024


def guided(rgb,planes,radius=5,epsilon=12.0**2):
    """Local RGB linear regression on class scores. Share the inverse across planes."""
    def mean(x):
        return cv2.blur(x,(2*radius+1,)*2,borderType=cv2.BORDER_REFLECT)
    r,g,b=cv2.split(rgb.astype(np.float32))
    mr,mg,mb=mean(r),mean(g),mean(b)
    rr,gg,bb=mean(r*r)-mr*mr+epsilon,mean(g*g)-mg*mg+epsilon,mean(b*b)-mb*mb+epsilon
    rg,rb,gb=mean(r*g)-mr*mg,mean(r*b)-mr*mb,mean(g*b)-mg*mb
    aa,dd,ff=gg*bb-gb*gb,rr*bb-rb*rb,rr*gg-rg*rg
    ab,ac,bc=rb*gb-rg*bb,rg*gb-rb*gg,rg*rb-rr*gb
    det=rr*aa+rg*ab+rb*ac
    result=np.empty_like(planes)
    for k in range(planes.shape[2]):
        p=planes[:,:,k]
        mp=mean(p)
        x,y,z=mean(r*p)-mr*mp,mean(g*p)-mg*mp,mean(b*p)-mb*mp
        u=(aa*x+ab*y+ac*z)/det
        v=(ab*x+dd*y+bc*z)/det
        w=(ac*x+bc*y+ff*z)/det
        bias=mp-u*mr-v*mg-w*mb
        result[:,:,k]=mean(u)*r+mean(v)*g+mean(w)*b+mean(bias)
    return np.clip(result,0,1)


def enlarge(probs,w,h):
    return cv2.resize(probs,(w,h),interpolation=cv2.INTER_LINEAR)


def head_box(face,score):
    face=np.asarray(face)
    if (face.shape!=(68,2) or score<.2 or not np.isfinite(score)
            or not np.all((face>=0)&(face<=1))):
        return None
    span=np.linalg.norm(face[16]-face[0])
    if not .035<=span<=.33:
        return None
    x,y=face[30]
    l,t,r,b=np.rint(np.clip([x-1.55*span,y-1.85*span,x+1.55*span,y+1.25*span],0,1)*SIZE).astype(int)
    return tuple(map(int,(l,t,r,b))) if min(r-l,b-t)>=96 else None


def merge_head(planes,local,box):
    l,t,r,b=box
    patch=planes[t:b,l:r]
    h,w=patch.shape[:2]
    y,x=np.ogrid[:h,:w]
    edge=np.minimum(np.minimum(x,w-1-x)/w,np.minimum(y,h-1-y)/h)
    blend=.68*np.clip(edge/.18,0,1).astype(np.float32)
    detail=enlarge(local,w,h)
    # Require face evidence in both views before accepting a zoomed prediction.
    if np.count_nonzero((patch[:,:,3]>.30)&(detail[:,:,3]>.45))<96:
        return False
    patch+=(detail-patch)*blend[:,:,None]
    return True


def refine(rgb,planes,alpha=None):
    check(rgb.shape==(SIZE,SIZE,3) and planes.shape==(SIZE,SIZE,len(LABELS)),"invalid refinement input")
    filtered=guided(rgb,planes)
    # Retain a small contribution from the model at high-frequency texture edges.
    filtered*=.90
    filtered+=planes*.10
    check(np.isfinite(filtered).all(),"invalid guided scores")
    ids=filtered.argmax(axis=2).astype(np.uint8)
    if alpha is not None:
        ids[alpha==0]=0
    confidence=filtered.max(axis=2)
    _,weight=feather(ids,width=4)
    t=np.clip((confidence-.33)/.38,0,1)
    weight=np.rint(weight*t*t*(3-2*t)).astype(np.uint8)
    if alpha is not None:
        weight[alpha<255]=0
    return ids,weight


def segment(image,gpu,face,score):
    small=cv2.resize(image,(SIZE,SIZE),interpolation=cv2.INTER_AREA)
    rgb=np.asarray(display(small))
    alpha=small[:,:,3] if small.shape[2]==4 else None
    probs,run=predict(rgb,gpu,scores=True)
    planes=enlarge(probs,SIZE,SIZE)
    info=dict(human=run,segmentation=VERSION,head_used=False)
    box=head_box(face,score)
    if box:
        l,t,r,b=box
        local,info["head_gpu"]=predict(rgb[t:b,l:r],gpu,scores=True)
        info["head_box"]=box
        info["head_used"]=merge_head(planes,local,box)
    maps=refine(rgb,planes,alpha)
    info["class_pixels"]=dict(zip(LABELS,np.bincount(maps[0].ravel(),minlength=len(LABELS)).tolist()))
    return maps,info
