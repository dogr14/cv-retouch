"""M6.4 Single-subject skin proof. No absolute coordinates or source-name branches."""
from PIL import Image
from pathlib import Path
import changzhao as cz
import cv2 as cv
import numpy as np
import sys,json,hashlib
cv.setNumThreads(2)
def reliable(f, span, confidence, yaw, shape):
    h,w=shape[:2]
    return (f.shape==(68,2) and np.isfinite(f).all()
            and np.isfinite([span,confidence,yaw]).all()
            and span>=25 and confidence>=.5 and .16<yaw<.84
            and (f>=0).all() and (f<[w,h]).all())

def check_output(roi,out,safe):
    diff=np.any(out!=roi,axis=2)
    if np.any(diff & ~safe): return 'skip_boundary'
    if not np.array_equal(roi[:,:,3:],out[:,:,3:]): return 'skip_alpha'
    if np.any((out==255)&(roi!=255)) or np.any((out==0)&(roi!=0)): return 'skip_clip'
    if cv.absdiff(roi,out).max()>14: return 'skip_delta'
    if not diff.any(): return 'skip_no_change'

def main(src):
    small=cz.load(src,small=True)
    xy,s,pose=cz.landmarks(small,gpu='RTX 2060')
    f=xy[23:91].astype('f')
    eye1,eye2=f[36:42].mean(0),f[42:48].mean(0)
    span=float(np.linalg.norm(eye1-eye2))
    yaw=float(np.dot(f[30]-eye1,eye2-eye1)/max(1,span**2))
    confidence=float(np.median(s[23:91]))
    meta=dict(source=Path(src).stem,eye_px=round(span,2),nose_ratio=round(yaw,3),score=round(confidence,3),provider=pose['provider'])
    def done(state):
        meta['state']=state
        meta.update({k:None for k,v in meta.items() if isinstance(v,float) and not np.isfinite(v)})
        Path('report.json').write_text(json.dumps(meta,indent=2))
        raise SystemExit(0)
    if not reliable(f,span,confidence,yaw,small.shape):
        done('skip_pose')
    h,w=small.shape[:2]
    pad=.45*span
    left,top=np.maximum(0,np.floor(f.min(0)-pad).astype(int))
    right,bottom=np.minimum([w,h],np.ceil(f.max(0)+pad).astype(int))
    im=cz.load(src)
    H,W=im.shape[:2]
    scale=np.array([W/w,H/h])
    x,y=np.rint(np.array([left,top])*scale).astype(int)
    r,b=np.rint(np.array([right,bottom])*scale).astype(int)
    roi=im[y:b,x:r].copy()
    P=np.rint((f+.5)*scale-.5-[x,y]).astype(np.int32)
    d=span*scale[0]
    def hull(points):
        a=np.zeros(roi.shape[:2],'uint8')
        cv.fillConvexPoly(a,cv.convexHull(points),1)
        return a
    def dist(m):
        return cv.distanceTransform(m,cv.DIST_L2,5)
    # Restrict to the lower face. Protect eye makeup, eyebrows, lips, nasal detail and hair.
    face=hull(np.vstack([P[1:16],P[17:27]]))
    protect=np.zeros_like(face)
    for i,j in [(17,22),(22,27),(36,42),(42,48),(48,68),(31,36)]:
        protect|=hull(P[i:j])
    probs,names,info=cz.segment(small,gpu='RTX 2060',scores=True)
    skin=cz.mask(probs[:,:,names.index('face_skin')],like=small)[top:bottom,left:right]
    skin=cz.mask(skin,like=roi)
    if not np.isfinite(probs).all(): done('skip_segmentation')
    foreign=probs[:,:,[names.index(n) for n in ('hair','clothes','background','accessories')]].sum(2)
    foreign=cz.mask(cz.mask(foreign,like=small)[top:bottom,left:right],like=roi)
    clear=dist((foreign<.18).astype('uint8'))>.025*d
    safe=clear&(dist(face)>.10*d)&(dist(1-protect)>.125*d)&(skin>.72)
    if roi.shape[2]==4: safe&=roi[:,:,3]==255
    rgb=roi[:,:,:3]
    red,g,blue=cv.split(rgb.astype('f'))
    # Exclude pale fibers, small bright ridges and the lateral face beside the wig.
    gray=cv.cvtColor(rgb,cv.COLOR_RGB2GRAY).astype('f')
    ridge=gray-cv.GaussianBlur(gray,(0,0),max(1,d*.012))
    hair=(red-g<10)|((ridge>7)&(red-g<30))
    edge=dist((~hair).astype('uint8'))
    safe&=(edge>.017*d)&(red-g<86)&(g>blue-19)&(g>60)&(red<252)
    uy,ux=np.indices(gray.shape,dtype='f')
    axis=(eye2-eye1)/span
    center=((eye1+eye2)*.5+.5)*scale-.5-[x,y]
    side=np.abs((ux-center[0])*axis[0]+(uy-center[1])*axis[1])/d
    safe&=side<.895
    weight=np.clip(dist(safe.astype('uint8'))/(.115*d),0,1)*np.clip((skin-.64)/.24,0,1)
    weight*=np.clip((.895-side)/.17,0,1)
    # Remove isolated fragments smaller than 1% of squared eye spacing.
    n,labels,stats,_=cv.connectedComponentsWithStats(safe.astype('uint8'))
    keep=stats[:,cv.CC_STAT_AREA]>=.01*d*d
    keep[0]=False
    safe &= keep[labels]
    weight[~safe]=0
    area=int(np.sum(weight>.35))
    meta['usable']=round(area/d**2,3)
    if area<.20*d*d: done('skip_mask')
    L=cv.cvtColor(rgb,cv.COLOR_RGB2GRAY)
    tone=float(np.median(L[weight>.35]))
    ev=int(np.clip(round((197-tone)*.45),0,14))
    meta.update(median=tone,exposure_steps=ev)
    out=cz.frequency(roi,weight,low=.32,high=.09,scale=float(np.clip(d/290,.85,2.3)))
    out=cz.apply(out,weight,exposure=ev)
    blend=(np.clip(weight*4,0,1)*np.clip((253-red)/24,0,1))[:,:,None]
    out=np.rint(roi+(out.astype('f')-roi)*blend).astype('uint8')
    diff=np.any(out!=roi,axis=2)
    reason=check_output(roi,out,safe)
    if reason: done(reason)
    allowed=np.zeros((H,W),dtype='uint8')
    allowed[y:b,x:r]=safe.astype('uint8')*255
    Image.fromarray(allowed).save('allowed.png')
    im[y:b,x:r]=out
    meta.update(changed=int(diff.sum()),max_delta=int(cv.absdiff(roi,out).max()),pixel_hash=hashlib.sha256(im).hexdigest())
    overlay=roi.copy()
    overlay[:,:,:3]=np.rint(rgb*(1-weight[:,:,None]*.65)+np.array([26,246,176])*weight[:,:,None]*.65).astype('uint8')

    def flatten(p):
        pic=Image.fromarray(p).convert('RGBA')
        bg=Image.new('RGB',pic.size,(225,222,220))
        bg.paste(pic,mask=pic.getchannel('A'))
        return np.asarray(bg)
    cz.save(np.hstack([flatten(cz.preview(q,size=350)) for q in (roi,overlay,out)]),'review.png')
    cz.save(im,'portrait.png')
    done('candidate')

if __name__=="__main__":
    main(sys.argv[1])
