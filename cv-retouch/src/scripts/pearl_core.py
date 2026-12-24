"""M1.3 single-person pearl finish. Native, tiled, deterministic CPU filters."""
from region_grade import LABELS, grid_indices
from retouch_core import check, cv2, np, number, fields, levels, maximum, quantize

VERSION = "m1.3"
FACE, BODY = (LABELS.index(n) for n in ("face_skin","body_skin"))
DEFAULT = dict(smooth=68,rose=25,sculpt=65,pearl=82,body=72)


def validate(p):
    fields(p,DEFAULT,"pearl")
    for k in DEFAULT:
        number(p[k],0,100,k)
        check(type(p[k]) is int,"integer percentages required")


def geometry(points,confidence,ids):
    """Return a conservative editing mode. Geometry in normalized image space."""
    pts = np.asarray(points,dtype=float)
    if pts.shape!=(68,2) or not np.isfinite(pts).all() or not np.all((pts>=0)&(pts<=1)):
        return "locked"
    if not confidence>=.20:
        return "locked"
    x,y = np.rint(pts[30]*1023).astype(int)
    if not np.any(ids[max(0,y-15):y+16,max(0,x-15):x+16]==FACE):
        return "locked"
    axis=pts[16]-pts[0]
    span=np.linalg.norm(axis)
    if span<.035 or np.linalg.norm(pts[45]-pts[36])<.25*span:
        return "locked"
    side=np.dot(pts[30]-pts[0],axis)/span**2
    widths=[np.linalg.norm(pts[j]-pts[i]) for i,j in ((36,39),(42,45))]
    if not .32<=side<=.68 or min(widths)<.65*max(widths) or min(widths)<.1*span:
        return "broad"
    return "detail"


def local_maps(ids,weight,points,mode):
    """Freeze semantic boundaries and the eye, brow, mouth and nostril exclusions."""
    check(mode in ("locked","broad","detail"),"invalid mode")
    weight=weight.copy()
    weight[(ids!=FACE)&(ids!=BODY)]=0
    if mode=="locked":
        weight[ids==FACE]=0
        return ids,weight
    pts=np.rint(np.asarray(points)*1023).astype(np.int32)
    mask=np.zeros_like(ids)
    for start,end in ((17,22),(22,27),(36,42),(42,48),(48,60),(31,36)):
        cv2.fillConvexPoly(mask,cv2.convexHull(pts[start:end]),255)
    span=np.linalg.norm(pts[0]-pts[16])
    d=cv2.distanceTransform(255-mask,cv2.DIST_L2,5)
    a=np.clip((d/span-.020)/.025,0,1)
    # Also protect misclassified body pixels within the facial features.
    weight=np.rint(weight*a*a*(3-2*a)).astype(np.uint8)
    return ids,weight


def blur(x,r):
    # Three box passes with bounded support; the caller supplies the halo.
    k=2*r+1
    for _ in range(3):
        x=cv2.blur(x,(k,k))
    return x


def accents(x,y,pts):
    """Sparse light fields in local face coordinates. No skin resampling."""
    axis=pts[16]-pts[0]
    span=np.linalg.norm(axis)
    ux,uy=axis/span
    def spot(p,w,h,shift=0):
        dx,dy=(x-p[0])/span,(y-p[1])/span
        u=dx*ux+dy*uy
        v=dy*ux-dx*uy-shift
        return np.exp(-.5*((u/w)**2+(v/h)**2))
    nose=spot(pts[30],.036,.031,.01)
    bridge=spot(pts[[27,30]].mean(0),.025,.091)
    cheek=0
    sheen=0
    for start in (36,42):
        eye=pts[start:start+6].mean(0)
        cheek+=spot(eye,.106,.082,.163)
        sheen+=spot(eye,.080,.018,.085)
    return nose,bridge,cheek,sheen


def finish(raw,alpha,smooth,tone,tint,contrast,shine,isface,p,dtype=np.uint8):
    alpha=alpha.copy()
    alpha[~isface]*=p["body"]*.01
    change=smooth[:,None]+tone[:,None]*(tint*(p["rose"]*.01)+contrast[:,None]*(p["sculpt"]*.01))
    target=raw+change
    target+=(np.array([255,247,255],np.float32)-target)*(shine*p["pearl"]*.01)[:,None]
    return quantize(raw+(target-raw)*alpha[:,None],dtype)


def render(image,maps,points,mode,p,*,probe=None):
    validate(p)
    h,w=image.shape[:2]
    ids,weight=maps
    check(ids.shape==weight.shape==(1024,1024),"invalid mask shape")
    check(not np.any(weight[(ids!=FACE)&(ids!=BODY)]),"non-skin weight")
    check(mode!="locked" or not weight[ids==FACE].any(),"unlocked face")
    pts=np.asarray(points,dtype=np.float32)*[w-1,h-1] if mode!="locked" else None
    width=np.linalg.norm(pts[0]-pts[16]) if pts is not None else min(w,h)*.14
    scale=np.clip(width/830,.25,2)
    fine,mid,wide=[max(1,round(scale*n)) for n in (2,11,31)]
    halo=3*wide+2
    out=image.copy() if probe is None else None
    effect=np.zeros((h,w),image.dtype) if probe is None else None
    xs,ys=grid_indices(w),grid_indices(h)
    for top in range(0,h,512):
        for left in range(0,w,768):
            idx=np.ix_(ys[top:top+512],xs[left:left+768])
            m=weight[idx]
            if not m.any():
                continue
            rh,rw=m.shape
            tile=image[top:top+rh,left:left+rw]
            face=ids[idx]==FACE
            if tile.shape[2]==4:
                m[tile[:,:,3]!=maximum(tile)]=0
            if probe is not None:
                step,rows=probe
                m[m<128]=0
                m[(np.arange(top,top+rh)%step)!=step//2,:]=0
                m[:,(np.arange(left,left+rw)%step)!=step//2]=0
            elif not p["body"]:
                m[~face]=0
            if not m.any():
                continue
            x0,y0=max(0,left-halo),max(0,top-halo)
            patch=levels(image[y0:top+rh+halo,x0:left+rw+halo,:3])
            light=cv2.cvtColor(patch,cv2.COLOR_RGB2GRAY)
            yy,xx=np.nonzero(m)
            ry,rx=yy+top-y0,xx+left-x0
            native=tile[yy,xx,:3]
            raw=levels(native)
            r,g,b=raw.T
            isface=face[yy,xx]
            # Discard saturated paint, near-white hair, deep outlines and gold.
            def unit(a):
                return np.clip(a,0,1)
            gate=unit((r-b+2)/14)*unit((r-g+1)/11)*unit((101-r+g)/27)
            gate*=unit((g-39)/40)*unit((48-g+b)/16)
            alpha=m[yy,xx].astype(np.float32)/255*gate
            if not alpha.any() and probe is None:
                continue
            v=light[ry,rx]
            lo,md,hi=[blur(light,q)[ry,rx] for q in (fine,mid,wide)]
            edge=1/(1+((lo-md)/9)**2+((v-lo)/12)**2)
            smooth=(.70*(lo-v)+.92*(md-lo)+.38*(hi-md))*edge*p["smooth"]*.01
            smooth[~isface]*=.74
            contrast=np.clip((md-hi)*.38,-9,9)
            reflect=unit((md-122)/98)*unit((249-md)/38)
            shine=reflect*(.042+.026*unit((lo-md)/9))
            blush=np.zeros_like(v)
            if mode=="detail" and isface.any():
                ix=np.flatnonzero(isface)
                x=(xx[ix]+left).astype(np.float32)
                y=(yy[ix]+top).astype(np.float32)
                tip,bridge,cheek,sheen=accents(x,y,pts)
                contrast[ix]+=6*bridge+3*cheek
                blush[ix]=cheek
                # Prefer the image's own specular texture to synthetic glitter.
                glints=unit((v[ix]-lo[ix]-1.5)/8)*(.25*cheek+.34*sheen)
                shine[ix]+=unit((v[ix]-105)/80)*(.45*tip+.10*bridge+.29*sheen+glints)
            tint=np.stack((-5+2*blush,-3-2*blush,8+8*unit((g-b+5)/30)+2*blush),axis=1)
            tint[isface,2]*=.67
            tint[isface,:2]-=4
            tone=unit((v-45)/77)*unit((269-v)/43)
            if probe is not None:
                rows.append((top+yy,left+xx,raw,alpha,smooth,tone,tint,contrast,shine,isface))
                continue
            dest=finish(raw,alpha,smooth,tone,tint,contrast,shine,isface,p,image.dtype)
            out[top+yy,left+xx,:3]=dest
            effect[top+yy,left+xx]=np.max(np.maximum(dest,native)-np.minimum(dest,native),axis=1)
    return out,effect
