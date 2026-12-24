"""Agent-facing diagnostics on the native composition, bounded to strips."""
import base64
import hashlib
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

from layer_preview import focus
from color_grade import luma_table
from region_grade import grid_indices, LABELS, SKIN
from retouch_core import check

SKIN_IDS=[LABELS.index(name) for name in SKIN]
LIMITS=("max_new_clipped","max_skin_changed")


class Stats:
    def __init__(self):
        self.hist=np.zeros((4,256),np.int64)
        self.skin_sum=np.zeros(3,np.float64)
        self.skin_count=0

    def add(self,rgb,skin):
        for i,plane in enumerate((*cv2.split(rgb),cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY))):
            self.hist[i]+=np.bincount(plane.ravel(),minlength=256)
        self.skin_sum+=rgb[skin].sum(axis=0)
        self.skin_count+=int(skin.sum())

    def result(self):
        n=int(self.hist[3].sum())
        check(n>0,"no fully opaque pixels in scope")
        y=self.hist[3].cumsum()
        return dict(pixels=n,mean_rgb=np.round(self.hist[:3]@np.arange(256)/n,3).tolist(),
                    luma_bins_16=self.hist[3].reshape(16,16).sum(axis=1).tolist(),
                    luma_percentiles={str(k):int(y.searchsorted(n*k/100)) for k in (5,50,95)},
                    black_rgb=self.hist[:3,0].tolist(),white_rgb=self.hist[:3,255].tolist(),
                    skin_pixels=self.skin_count,
                    skin_mean_rgb=np.round(self.skin_sum/self.skin_count,3).tolist() if self.skin_count else None)


def measure(before,after,grid,protected,labels,limits,steps=None,*,native_mask=None,alpha_mask=None):
    h,w=before.shape[:2]
    contour=alpha_mask is not None
    if contour:
        check(before.shape[2]==4 and after is not None and alpha_mask.shape==(h,w),"invalid contour audit")
    gained=lost=alpha_outside=0
    xs=grid_indices(w)
    src,dst=Stats(),Stats()
    changed=new_clipped=skin_changed=blocked=outside=alpha=0
    tables=[]
    for p in steps or []:
        table=luma_table(p["luma"]) if "luma" in p else np.ones(256,np.float32)
        tables.append(table if p["opacity"] else np.zeros_like(table))
    allowed=np.maximum.reduce(tables)>0 if tables else np.ones(256,bool)
    outside_luma=0
    densest=0
    centre=None
    for y in range(0,h,128):
        a=before[y:y+128]
        ix=np.ix_(grid_indices(h,y,y+len(a)),xs)
        selected=grid[ix]>0
        if native_mask is not None:
            selected &= native_mask[y:y+len(a)]>0
        if a.shape[2]==4 and not contour:
            selected &= a[...,3]==255
        skin=np.isin(labels[ix],SKIN_IDS)
        if after is not None:
            b=after[y:y+len(a)]
            diff=cv2.absdiff(a,b)
            planes=cv2.split(diff)
            delta=cv2.max(cv2.max(*planes[:2]),planes[2])>0
            if contour:
                edge=planes[3]>0
                authorized=selected & (alpha_mask[y:y+len(a)]>0) & ~protected[ix]
                alpha_outside+=int(np.count_nonzero(edge & ~authorized))
                old,new=a[...,3]>=128,b[...,3]>=128
                gained+=int(np.count_nonzero(new & ~old))
                lost+=int(np.count_nonzero(old & ~new))
                # Compare colors only where both samples are opaque. Include
                # coverage-only differences when auditing the write boundary.
                selected &= (a[...,3]==255)&(b[...,3]==255)
                permitted=selected | (authorized & ((a[...,3]>0)|(b[...,3]>0)))
                delta |= edge
            else:
                permitted=selected
            outside+=int(np.count_nonzero(delta & ~permitted))
            blocked+=int(np.count_nonzero(delta & protected[ix]))
            if len(planes)==4:
                alpha+=int(np.count_nonzero(planes[3]))
            skin_changed+=int(np.count_nonzero(delta & skin))
            if delta.any():
                changed+=int(delta.sum())
                # Keep review crops on actual edits even for sparse highlights.
                # For a cutout prefer a visible skin boundary over diffuse
                # antialiasing on clothing or stray transparent pixels.
                focus_mask=(old!=new) if contour else delta
                density=focus_mask.sum(axis=0)
                if contour:
                    density+=2*(focus_mask & skin).sum(axis=0)
                columns=np.add.reduceat(density,np.arange(0,w,128))
                peak=int(columns.argmax())
                if columns[peak]>densest:
                    densest=int(columns[peak])
                    rows,cols=np.nonzero(focus_mask[:,peak*128:peak*128+128])
                    centre=(peak*128+int(cols.mean()),y+int(rows.mean()))
                if not allowed.all():
                    gray=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY)
                    outside_luma+=int(np.count_nonzero(delta & ~allowed[gray]))
                rgb_change=delta & selected if contour else delta
                x,z=a[rgb_change,:3],b[rgb_change,:3]
                new_black=(z==0)&(x!=0)
                new_white=(z==255)&(x!=255)
                new_clipped+=int(np.count_nonzero(np.any(new_black|new_white,axis=1)))
        if not selected.any():
            continue
        s=skin[selected]
        src.add(a[selected,:3].reshape(-1,1,3),s[:,None])
        if after is not None:
            dst.add(b[selected,:3].reshape(-1,1,3),s[:,None])
    report=dict(before=src.result(),coverage=round(int(src.hist[3].sum())/(w*h),8),
                baseline_sha256=hashlib.sha256(before).hexdigest())
    if after is not None:
        gates=dict(outside=outside==0,protected=blocked==0,alpha=alpha==0,luma=outside_luma==0)
        if contour:
            gates.update(alpha=alpha_outside==0,visible_edge=gained+lost>0)
            report["contour"]=dict(gained=gained,lost=lost,threshold=128,alpha_outside=alpha_outside)
        report.update(luma_eligible_pixels=[int(src.hist[3][table>0].sum()) for table in tables],
                      outside_luma_changed=outside_luma,review_center=centre)
        for name,count in zip(LIMITS,(new_clipped,skin_changed)):
            if name in limits:
                gates[name]=count<=limits[name]
        report.update(after=dst.result(),changed=changed,new_clipped=new_clipped,skin_changed=skin_changed,
                      outside_changed=outside,protected_changed=blocked,alpha_changed=alpha,
                      checks=gates,passed=all(gates.values()),pixel_sha256=hashlib.sha256(after).hexdigest())
    return report


def evidence(before,after,grid,proxy,centre=None):
    h,w=before.shape[:2]
    if centre is None:
        l,t,r,b=focus(grid,w,h)
    else:
        l=max(0,min(w-512,centre[0]-256))
        t=max(0,min(h-512,centre[1]-256))
        r,b=min(l+512,w),min(t+512,h)
    files={}
    for name,frame in (("before",before),("after",after)):
        if frame is None:
            continue
        out=BytesIO()
        proxy(frame,out,1600)
        files[name+".jpg"]=base64.b64encode(out.getvalue()).decode("ascii")
        out=BytesIO()
        Image.fromarray(frame[t:b,l:r]).save(out,format="PNG",compress_level=1)
        files[name+"-crop.png"]=base64.b64encode(out.getvalue()).decode("ascii")
    return dict(files=files,box=[l,t,r,b])
