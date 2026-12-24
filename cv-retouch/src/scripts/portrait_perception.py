"""Read-only, aligned portrait measurements for an external Agent. No model calls."""
import base64
from io import BytesIO
import math

import cv2
import numpy as np
from PIL import Image

from color_metrics import Stats, SKIN_IDS
from region_grade import LABELS, grid_indices
from retouch_core import check

VERSION="changzhao.perception/1"
FACE=LABELS.index("face_skin")
BODY=LABELS.index("body_skin")
MIN_SKIN=128
MAX_CROPS=4


def unavailable(reason,n=0):
    return dict(status="insufficient",reason=reason,samples=int(n))


def palette(rgb,labels):
    # Circular hue means are only meaningful for nonneutral, coherent samples.
    result={}
    if len(rgb):
        hsv=cv2.cvtColor(rgb[:,None,:],cv2.COLOR_RGB2HSV)[:,0,:]
    for i,name in enumerate(LABELS):
        if not len(rgb):
            result[name]=unavailable("no samples")
            continue
        pick=(labels==i)&(hsv[:,1]>=35)&(hsv[:,2]>=32)
        n=int(pick.sum())
        if n<64:
            result[name]=unavailable("too few chromatic samples",n)
            continue
        angle=hsv[pick,0].astype(float)*np.pi/90
        vector=np.exp(1j*angle).mean()
        strength=abs(vector)
        result[name]=dict(samples=n,coherence=round(float(strength),3),
            hue_deg=round(float(np.angle(vector)*180/np.pi)%360,2)%360 if strength>=.35 else None,
            status="measured" if strength>=.35 else "mixed")
    gaps={}
    bg=result["background"].get("hue_deg")
    for name in ("hair","clothes","face_skin"):
        hue=result[name].get("hue_deg")
        gaps[name]=round(abs((hue-bg+180)%360-180),2) if None not in (hue,bg) else None
    return dict(regions=result,background_gap_deg=gaps)


def skin_color(rgb):
    if len(rgb)<MIN_SKIN:
        return unavailable("not enough weighted skin samples",len(rgb))
    lab=cv2.cvtColor(rgb[:,None,:].astype(np.float32)/255,cv2.COLOR_RGB2Lab)[:,0,:]
    mid=np.median(lab,axis=0)
    dist=np.linalg.norm(lab[:,1:]-mid[1:],axis=1)
    return dict(status="measured",samples=len(rgb),median_lab=mid.astype(float).round(2).tolist(),
                chroma_spread_p90=round(float(np.percentile(dist,90)),2))


def eyes(frame,labels,weight,selected,rec):
    # Relative positions are in face coordinates so the samples rotate with the head.
    h,w=frame.shape[:2]
    pts=np.asarray(rec.get("landmarks",[]),float)
    if rec.get("mode")!="detail" or pts.shape!=(68,2) or not np.isfinite(pts).all():
        return unavailable("frontal landmarks unavailable or locked")
    pts=pts*[w-1,h-1]
    span=np.linalg.norm(pts[16]-pts[0])
    if span<150 or span>max(h,w) or np.linalg.norm(pts[45]-pts[36])<.25*span:
        return unavailable("unreliable landmark scale")
    unit=(pts[16]-pts[0])/span
    down=np.array([-unit[1],unit[0]])
    angle=math.degrees(math.atan2(unit[1],unit[0]))

    def patch(center,rx,ry):
        x,y=map(round,center)
        axes=(round(rx*span),round(ry*span))
        radius=max(axes)+2
        l,t,r,b=max(0,x-radius),max(0,y-radius),min(w,x+radius+1),min(h,y+radius+1)
        if r<=l or b<=t:
            return unavailable("outside frame")
        mask=np.zeros((b-t,r-l),np.uint8)
        cv2.ellipse(mask,(x-l,y-t),axes,angle,0,360,1,-1)
        ix=np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))
        ok=(mask>0)&(labels[ix]==FACE)&(weight[ix]>=96)&selected[ix]
        roi=frame[t:b,l:r]
        if frame.shape[2]==4:
            ok &= roi[...,3]==255
        count=int(ok.sum())
        if count<max(32,.5*np.pi*axes[0]*axes[1]):
            return unavailable("partly occluded, protected or outside scope",count)
        gray=cv2.cvtColor(roi,cv2.COLOR_RGB2GRAY)
        return dict(status="measured",samples=count,center=[x,y],median_y=float(np.median(gray[ok])))

    result={}
    for start in (36,42):
        center=pts[start:start+6].mean(axis=0)
        under=patch(center+.081*span*down,.062,.016)
        cheek=patch(center+.162*span*down,.066,.028)
        if "median_y" not in under or "median_y" not in cheek:
            result[str(start)]=dict(status="insufficient",under=under,cheek=cheek)
        else:
            result[str(start)]=dict(status="measured",under=under,cheek=cheek,
                cheek_minus_under_y=cheek["median_y"]-under["median_y"])
    return dict(status="measured" if all(v["status"]=="measured" for v in result.values())
                else "partial" if any(v["status"]=="measured" for v in result.values()) else "insufficient",
                by_landmark=result)


def feature_safe_grid(rec,w,h):
    """Restrict dark-point checks to the inner face, away from painted features."""
    pts=np.asarray(rec.get("landmarks",[]),float)
    if rec.get("mode")!="detail" or pts.shape!=(68,2) or not np.isfinite(pts).all():
        return None
    native=pts*[w-1,h-1]
    span=float(np.linalg.norm(native[16]-native[0]))
    if span<150:
        return None
    scale=1024/np.array([w,h])
    p=np.rint(native*scale).astype(np.int32)
    area=np.zeros((1024,1024),np.uint8)
    cv2.fillConvexPoly(area,cv2.convexHull(p[:27]),1)
    for start,end in ((17,22),(22,27),(31,36),(48,60)):
        cv2.fillConvexPoly(area,cv2.convexHull(p[start:end]),0)
    for i in (36,42):
        # Extra space for lashes, liner and eyeshadow beyond the eye contour.
        center=tuple(np.rint(native[i:i+6].mean(axis=0)*scale).astype(int))
        axes=tuple(np.ceil(span*scale*[.24,.15]).astype(int))
        cv2.ellipse(area,center,axes,0,0,360,0,-1)
    radii=np.maximum(1,np.ceil(span*scale*.035).astype(int))
    return cv2.erode(area,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,tuple(2*radii+1)))>0


def native_skin(frame,reference,selected,labels,weight,rec):
    """Measure fully eligible 9x9 face neighbourhoods with overlapping strip halos."""
    h,w=frame.shape[:2]
    valid=selected & (labels==FACE) & (weight>=128)
    if not valid.any():
        return unavailable("no reliable facial skin in scope")
    xs,ys=grid_indices(w),grid_indices(h)
    safe=feature_safe_grid(rec,w,h)
    kernel=np.ones((9,9),np.uint8)
    n=bright=outliers=checked=0
    peaks={}
    energy=np.zeros(2,float)
    for y in range(0,h,192):
        top,bottom=max(0,y-4),min(h,y+196)
        mask=valid[np.ix_(ys[top:bottom],xs)]
        if not mask.any():
            continue
        roi=frame[top:bottom]
        if roi.shape[2]==4:
            mask &= roi[...,3]==255
        active=cv2.erode(mask.astype(np.uint8),kernel,borderType=cv2.BORDER_CONSTANT,borderValue=0)>0
        active[:y-top]=False
        active[y-top+192:]=False
        iy,ix=np.nonzero(active)
        if not len(ix):
            continue
        n+=len(ix)
        gray=cv2.cvtColor(roi,cv2.COLOR_RGB2GRAY)
        tone=gray[iy,ix].astype(np.float32)
        mean=cv2.blur(gray,(9,9))[iy,ix]
        chroma=np.ptp(roi[iy,ix,:3],axis=1)
        glare=(tone>=240)&(chroma<=36)
        dark=np.zeros(len(ix),bool)
        if safe is not None:
            interior=safe[ys[iy+top],xs[ix]] & (chroma<95)
            checked+=int(interior.sum())
            dark=interior & (mean-tone>=18)&(tone==cv2.erode(gray,np.ones((5,5),np.uint8))[iy,ix])
            # Reject linear edges. All sampled neighbours lie in the eroded 9x9 patch.
            possible=np.flatnonzero(dark)
            if len(possible):
                ring=np.stack([gray[iy[possible]+dy,ix[possible]+dx] for dy,dx in
                               ((0,4),(0,-4),(4,0),(-4,0),(3,3),(-3,3),(3,-3),(-3,-3))])
                dark[possible] &= (ring.min(axis=0)>=tone[possible]+10)&(np.ptp(ring,axis=0)<=20)
        bright+=int(glare.sum())
        outliers+=int(dark.sum())
        for key,keep,score in (("highlights",glare,tone),("dark_points",dark,mean-tone)):
            if keep.any():
                i=int(np.argmax(np.where(keep,score,-1)))
                if key not in peaks or peaks[key]["value"]<score[i]:
                    peaks[key]=dict(value=float(score[i]),center=[int(ix[i]),int(iy[i])+top])
        for i,image in enumerate((frame,reference)):
            if image is None:
                continue
            plane=gray if i==0 else cv2.cvtColor(image[top:bottom],cv2.COLOR_RGB2GRAY)
            residual=cv2.absdiff(plane,cv2.blur(plane,(3,3)))[iy,ix]
            energy[i]+=np.minimum(residual,12).sum(dtype=np.float64)
    if n<512:
        return unavailable("too few fully selected skin neighbourhoods",n)
    current,base=energy/n
    ratio=round(float(current/base),3) if reference is not None and base>=.5 else None
    return dict(status="measured",pixels=n,highlight_pixels=bright,highlight_fraction=round(bright/n,6),
                dark_points=outliers if checked>=MIN_SKIN else None,dark_samples=checked,
                peaks=peaks,texture=round(float(current),4),
                reference_texture=round(float(base),4) if reference is not None else None,
                texture_ratio=ratio,texture_status="measured" if ratio is not None else "weak or absent reference")


def analyze(frame,grid,labels,weight,rec,reference=None):
    h,w=frame.shape[:2]
    check(frame.dtype==np.uint8 and frame.ndim==3 and frame.shape[2] in (3,4),"invalid image")
    check(all(g.shape==(1024,1024) for g in (grid,labels,weight)),"invalid grids")
    if reference is not None:
        check(reference.shape==frame.shape and reference.dtype==frame.dtype,"reference not registered")
        if frame.shape[2]==4:
            check(np.array_equal(reference[...,3],frame[...,3]),"reference alpha mismatch")
    selected=grid>0
    stats=Stats()
    step=max(1,math.ceil(math.sqrt(w*h/500000)))
    colors,ids,weights=[],[],[]
    best_count=0
    example=None
    xs=grid_indices(w)
    for y in range(0,h,128):
        block=frame[y:y+128]
        ix=np.ix_(grid_indices(h,y,y+len(block)),xs)
        valid=selected[ix]
        if block.shape[2]==4:
            valid &= block[...,3]==255
        if not valid.any():
            continue
        counts=np.add.reduceat(valid.sum(axis=0),np.arange(0,w,128))
        peak=int(counts.argmax())
        if counts[peak]>best_count:
            best_count=int(counts[peak])
            py,px=np.nonzero(valid[:,peak*128:peak*128+128])
            example=[peak*128+int(px.mean()),y+int(py.mean())]
        classes=labels[ix]
        stats.add(block[valid,:3].reshape(-1,1,3),np.isin(classes[valid],SKIN_IDS)[:,None])
        sl=np.s_[(-y)%step::step,::step]
        pick=valid[sl]
        colors.append(block[sl][pick,:3])
        ids.append(classes[sl][pick])
        weights.append(weight[ix][sl][pick])
    exposure=stats.result()
    yhist=stats.hist[3]
    p=exposure["luma_percentiles"]
    n=exposure["pixels"]
    exposure.update(range_p95_p05=p["95"]-p["5"],near_black_fraction=round(float(yhist[:6].sum()/n),6),
                    near_white_fraction=round(float(yhist[250:].sum()/n),6))
    rgb,semantic,weights=map(np.concatenate,(colors,ids,weights))
    skin={LABELS[k]:skin_color(rgb[(semantic==k)&(weights>=128)]) for k in (FACE,BODY)}
    face,body=skin["face_skin"],skin["body_skin"]
    skin["face_body_ab_gap"]=None
    if all(v["status"]=="measured" for v in (face,body)):
        a,b=np.array(face["median_lab"]),np.array(body["median_lab"])
        skin["face_body_ab_gap"]=round(float(np.linalg.norm((a-b)[1:])),2)
    return dict(exposure=exposure,sample_stride=step,example_center=example,skin=skin,palette=palette(rgb,semantic),
                facial_detail=native_skin(frame,reference,selected,labels,weight,rec),
                under_eye=eyes(frame,labels,weight,selected,rec))


def suggestions(report):
    """Rank checks for human review. These are flags, never executable edits."""
    rows=[]
    def flag(priority,reason,metric,value,threshold,tool,stop,center=None):
        rows.append(dict(priority=priority,reason=reason,metric=metric,value=value,threshold=threshold,
                         tool=tool,stop_if=stop,center=center))
    exposure=report["exposure"]
    if exposure["pixels"]>=512:
        for key in ("near_black_fraction","near_white_fraction"):
            v=exposure[key]
            if v>=.02:
                flag(1,"check_tonal_extremes","exposure."+key,v,">=0.02","curves",
                     "intentional silhouette, backdrop or light source, or no recoverable detail")
        if exposure["range_p95_p05"]<35:
            flag(3,"check_low_contrast","exposure.range_p95_p05",exposure["range_p95_p05"],
                 "<35","curves","deliberately soft lighting or a uniform selection")
    detail=report["facial_detail"]
    if detail["status"]=="measured":
        ratio=detail["texture_ratio"]
        if ratio is not None and ratio<.65:
            flag(1,"check_detail_loss","facial_detail.texture_ratio",ratio,"<0.65","manual_review",
                 "reference texture is noise or smoothing was intended")
        if detail["highlight_fraction"]>=.01:
            flag(2,"check_bright_skin","facial_detail.highlight_fraction",detail["highlight_fraction"],
                 ">=0.01","curves","makeup, intentional glow or no visible hotspot",
                 detail["peaks"]["highlights"]["center"])
        if detail["dark_points"]:
            flag(3,"check_small_dark_detail","facial_detail.dark_points",detail["dark_points"],
                 ">0","manual_review","identity mark, shadow, makeup or uncertain cause",
                 detail["peaks"]["dark_points"]["center"])
    for k,v in report["under_eye"].get("by_landmark",{}).items():
        if v.get("cheek_minus_under_y",0)>=12:
            flag(2,"check_under_eye_lighting","under_eye.by_landmark."+k+".cheek_minus_under_y",
                 v["cheek_minus_under_y"],">=12","manual_review","occlusion, makeup or natural shadow",
                 v["under"]["center"])
    gap=report["skin"]["face_body_ab_gap"]
    if gap is not None and gap>=8:
        flag(2,"compare_skin_lighting","skin.face_body_ab_gap",gap,">=8","color_balance",
             "different lighting or intentional makeup")
    for k in ("face_skin","body_skin"):
        spread=report["skin"][k].get("chroma_spread_p90")
        if spread is not None and spread>=12:
            flag(3,"check_color_variation","skin."+k+".chroma_spread_p90",spread,">=12",
                 "manual_review","mixed light, makeup or uncertain segmentation")
    return sorted(rows,key=lambda r:r["priority"])


def crops(frame,reference,grid,report):
    """Paired native crops. Mask unavailable pixels on both sides."""
    h,w=frame.shape[:2]
    targets=[r["center"] for r in report["suggestions"] if r["center"]]
    faces=report["under_eye"].get("by_landmark",{})
    targets.extend(row["under"]["center"] for row in faces.values() if row["status"]=="measured")
    evidence=[]
    files={}
    # Always provide one scoped comparison, even if there were no local flags.
    if not targets:
        targets.append(report["example_center"])
    for x,y in targets:
        if len(evidence)>=MAX_CROPS:
            break
        l,t=max(0,min(w-384,x-192)),max(0,min(h-384,y-192))
        r,b=min(w,l+384),min(h,t+384)
        if any(e["box"]==[l,t,r,b] for e in evidence):
            continue
        included=grid[np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))]>0
        if frame.shape[2]==4:
            included &= frame[t:b,l:r,3]==255
        if not included.any():
            continue
        item=dict(box=[l,t,r,b],center=[x,y])
        for tag,image in (("current",frame),("reference",reference)):
            if image is None:
                continue
            rgb=image[t:b,l:r,:3].copy()
            rgb[~included]=[105,106,110]
            buf=BytesIO()
            Image.fromarray(rgb).save(buf,"PNG",compress_level=1)
            name=f"analysis-{tag}-{len(evidence)}.png"
            files[name]=base64.b64encode(buf.getvalue()).decode("ascii")
            item[tag]=name
        evidence.append(item)
    return evidence,files
