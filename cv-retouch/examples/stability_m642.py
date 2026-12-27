"""M6.4.2 Single-subject skin proof. No absolute coordinates or source-name branches."""
from PIL import Image
from pathlib import Path
import changzhao as cz
import cv2 as cv
import numpy as np
import sys,json,hashlib
cv.setNumThreads(2)
def check_output(roi,out,safe):
    diff=np.any(out!=roi,axis=2)
    if np.any(diff & ~safe): return 'skip_boundary'
    if roi.shape[2] == 4 and np.any(diff & (roi[..., 3] != 255)): return 'skip_alpha'
    if not np.array_equal(roi[:,:,3:],out[:,:,3:]): return 'skip_alpha'
    if np.any((out==255)&(roi!=255)) or np.any((out==0)&(roi!=0)): return 'skip_clip'
    if cv.absdiff(roi,out).max()>14: return 'skip_delta'
    if not diff.any(): return 'skip_no_change'

def main(src):
    small=cz.load(src,small=True)

    meta = dict(source=Path(src).stem)

    def done(state):
        if state != 'candidate':
            cz.save(cz.preview(small, size=480), 'preview.png')
        meta['state'] = state
        Path('report.json').write_text(json.dumps(meta, indent=2, allow_nan=False), 'utf8')
        raise SystemExit(0)

    def fallback(previous):
        meta['baseline_state'] = previous
        trial = {}
        meta['recovery'] = trial
        result = recover(src, small, trial)
        if result is None:
            done(previous)
        im, box, d, safe, weight = result
        meta['roi_xyxy'] = list(box)
        render(im, box, d, safe, weight, meta, done)

    initial(src, small, meta, done, fallback)


def initial(src, small, meta, done, fallback):
    probs, names, info = cz.segment(small, gpu='RTX 2060', scores=True)
    if not np.isfinite(probs).all():
        done('skip_segmentation')
    geometry = locate(small, probs, names, meta)
    geometry, probs = orientation(small, probs, names, geometry, meta)
    if geometry is None:
        return fallback('skip_pose')
    f, eye1, eye2, span = geometry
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
    meta['roi_xyxy'] = [int(v) for v in (x,y,r,b)]
    P=np.rint((f+.5)*scale-.5-[x,y]).astype(np.int32)
    d=span*scale[0]

    uy, ux = np.indices(roi.shape[:2], dtype='f')
    axis = (eye2-eye1)/span
    center = ((eye1+eye2)*.5+.5)*scale-.5-[x,y]
    side = np.abs((ux-center[0])*axis[0]+(uy-center[1])*axis[1])/d

    def maps(scores, labels, frame, box):
        xa, ya, xb, yb = box
        def project(channel):
            patch = cz.mask(channel.clip(0, 1), like=frame)[ya:yb, xa:xb]
            return cz.mask(patch, like=roi)
        excluded = [labels.index(n) for n in ('hair','clothes','background','accessories')]
        return (project(scores[:, :, labels.index('face_skin')]),
                project(scores[:, :, excluded].sum(2)))

    skin, foreign = maps(probs, names, small, (left,top,right,bottom))
    safe, weight = skin_weights(roi, P, d, skin, foreign, side, meta)
    meta['usable'] = round(float((weight > .35).sum()/d**2), 4)
    if (weight > .35).sum() < .20*d*d:
        # Retain surrounding head context for a second, higher-resolution parse.
        margin = int(np.ceil(1.25 * span))
        x0, y0 = max(0,left-margin), max(0,top-margin)
        crop = small[y0:bottom+margin, x0:right+margin]
        turn = meta["quarter_turn"]
        frame = np.ascontiguousarray(np.rot90(crop, turn))
        local, labels, _ = cz.segment(frame, gpu='RTX 2060', scores=True)
        local = np.rot90(local, -turn)
        if not np.isfinite(local).all():
            done('skip_segmentation')
        ls, lf = maps(local, labels, crop, (left-x0,top-y0,right-x0,bottom-y0))
        meta['first_pass'] = dict(areas=meta['areas'], usable=meta['usable'])
        # Veto global non-face regions even when the close-up is confident.
        ls[skin < .35] = 0
        lf = np.maximum(lf, foreign)
        safe, weight = skin_weights(roi, P, d, ls, lf, side, meta)
        meta['usable'] = round(float((weight > .35).sum()/d**2), 4)
        if (weight > .35).sum() < .20*d*d:
            return fallback('skip_mask')
    render(im, (x,y,r,b), d, safe, weight, meta, done)


def render(im, box, d, safe, weight, meta, done):
    H,W = im.shape[:2]
    x,y,r,b = box
    roi = im[y:b,x:r].copy()
    rgb = roi[:, :, :3]
    red = rgb[:, :, 0].astype('f')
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
