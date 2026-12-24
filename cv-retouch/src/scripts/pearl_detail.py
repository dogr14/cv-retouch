"""Native face-local masks and bounded, paired calibration for M1.4."""
from pearl_core import FACE, cv2, np, check, number, fields, grid_indices
from retouch_core import levels, quantize
from region_grade import features, measure

VERSION = "m1.4"
AXES = ("depth","blush","under_eye","shimmer","lip_gloss")
ZERO = dict.fromkeys(AXES,0)
DEFAULT = dict(zip(AXES,(50,20,50,55,50)))


def validate(p):
    fields(p,AXES,"detail")
    for k in AXES:
        number(p[k],0,100,k)
        check(type(p[k]) is int,"integer settings required")


def unit(x):
    return np.clip(x,0,1)


def paired(source,target,*,local=False):
    check(source.shape==target.shape,"paired dimensions or channels differ")
    if source.shape[2]==4:
        check(np.array_equal(source[:,:,3],target[:,:,3]),"alpha mismatch")
    step=max(1,min(source.shape[:2])//500)
    a,b=[im[::step,::step] for im in (source,target)]
    valid=a[:,:,3]==255 if a.shape[2]==4 else np.ones(a.shape[:2],bool)
    gray=[cv2.cvtColor(im[:,:,:3],cv2.COLOR_RGB2GRAY)[valid] for im in (a,b)]
    check(valid.sum()>=256 and min(np.std(t) for t in gray)>5,"insufficient reference detail")
    correlation=float(np.corrcoef(*gray)[0,1])
    check(correlation>(.9 if local else .985),"need an aligned edit of the same frame")
    result=dict(correlation=correlation)
    if local:
        # A local retouch can change shading without moving any features.
        planes=[cv2.cvtColor(im[:,:,:3],cv2.COLOR_RGB2GRAY).astype(np.float32)
                for im in (source,target)]
        window=cv2.createHanningWindow(planes[0].shape[::-1],cv2.CV_32F)
        shift,response=cv2.phaseCorrelate(*planes,window)
        check(response>.25 and np.hypot(*shift)<1,"face features not aligned")
        result.update(shift=shift,response=response)
    return result


def crop(image,points):
    h,w=image.shape[:2]
    pts=np.asarray(points,dtype=np.float32)*np.array([w-1,h-1],np.float32)
    span=float(np.linalg.norm(pts[16]-pts[0]))
    x,y=map(int,pts[30])
    radius=round(span*.71)
    box=[max(0,x-radius),max(0,y-radius),min(w,x+radius),min(h,y+radius)]
    return box,pts-box[:2],span


def build(image,maps,points):
    box,p,span=crop(image,points)
    l,t,r,b=box
    check(span>=95 and (b-t)*(r-l)<=11_000_000,"face outside supported detail scale")
    roi=image[t:b,l:r]
    h,w=image.shape[:2]
    ix=np.ix_(grid_indices(h,t,b),grid_indices(w,l,r))
    labels,feather=[arr[ix] for arr in maps]
    valid=labels==FACE
    if roi.shape[2]==4:
        valid &= roi[:,:,3]==255
    red,green,blue=cv2.split(roi[:,:,:3].astype(np.float32))
    light=cv2.cvtColor(roi[:,:,:3],cv2.COLOR_RGB2GRAY).astype(np.float32)
    skin=unit((red-blue+2)/14)*unit((red-green+1)/11)*unit((93-red+green)/28)
    skin*=unit((green-43)/42)*unit((45-green+blue)/16)*valid*(feather/np.float32(255))
    # Additional native protection, independent of the feathered semantic grid.
    protect=np.zeros(valid.shape,np.uint8)
    for start,end in ((17,22),(22,27),(36,42),(42,48),(31,36)):
        cv2.fillConvexPoly(protect,cv2.convexHull(np.rint(p[start:end]).astype(np.int32)),1)
    skin*=unit((cv2.distanceTransform(1-protect,cv2.DIST_L2,5)/span-.016)/.020)
    y,x=np.indices(valid.shape,dtype=np.float32)
    ux,uy=map(float,(p[16]-p[0])/span)

    def bell(c,sx,sy,dx=0,dy=0):
        a=(x-float(c[0]))/span
        b=(y-float(c[1]))/span
        return np.exp(-.5*(((a*ux+b*uy-dx)/sx)**2+((b*ux-a*uy-dy)/sy)**2))

    cheeks=np.zeros_like(light)
    eyes=np.zeros_like(light)
    for start,sign in ((36,-1),(42,1)):
        center=p[start:start+6].mean(0)
        cheeks+=bell(center,.109,.084,.045*sign,.165)
        eyes+=bell(center,.074,.012,0,.079)
    plane=bell(p[30],.39,.355,0,.058)
    side=bell(p[30],.053,.13,-.059,-.085)+bell(p[30],.045,.12,.067,-.075)
    shadow=bell(p[57],.11,.038,0,.007)
    depth=unit(.65*plane+.35*side+.29*shadow-.39*bell(p[30],.04,.072))*skin
    depth*=unit((light-50)/86)
    # Reflect actual fine structure, plus sparse deterministic soft glints.
    radius=max(.55,span*.0016)
    detail=light-cv2.GaussianBlur(light,(0,0),radius*1.8)
    peaks=unit((detail-1.5)/11)
    noise=np.random.default_rng(1401).random(valid.shape,dtype=np.float32)
    # Equal expected fleck count at different portrait magnifications.
    density=min(.04,.011*(820/span)**2)
    flecks=cv2.GaussianBlur(unit((noise-(1-density))/density)**2,(0,0),radius)
    glint=unit(peaks*.48+flecks*(radius**2*5.2))
    lit=unit((light-99)/82)
    shimmer=unit(cheeks+.55*eyes)*skin*lit*glint
    undereye=eyes*skin*lit*(.65+.35*peaks)
    # Reopen only red vermilion within the outer lip polygon. Protect oral cavity.
    lips=np.zeros(valid.shape,np.uint8)
    cv2.fillPoly(lips,[np.rint(p[48:60]).astype(np.int32)],1)
    cv2.fillPoly(lips,[np.rint(p[60:68]).astype(np.int32)],0)
    redmask=unit((red-green-29)/31)*unit((red-blue-18)/23)*unit((green-34)/41)
    redmask*=valid*(protect==0)
    lip=unit(cv2.distanceTransform(lips,cv2.DIST_L2,5)/(.011*span))*redmask
    below=p[66]*.72+p[57]*.28
    lower=bell(below,.078,.018)
    bow=bell(p[51],.039,.012,0,-.009)
    gloss=lip*(lower+bow*.75)*(.48+.52*peaks)
    if np.count_nonzero(gloss>.08)<max(20,span*span*.0004):
        gloss.fill(0)
    masks=np.stack((depth,cheeks*skin,undereye,shimmer,gloss),axis=-1)
    return box,np.rint(unit(masks)*255).astype(np.uint8)


def mix(rgb,masks,p):
    """Pointwise, so the search sample is identical to native rendering."""
    depth,blush,eye,glint,lip=[masks[...,i].astype(np.float32)*(p[k]/25500.) for i,k in enumerate(AXES)]
    value=levels(rgb)-depth[...,None]*15
    value+=blush[...,None]*np.array([3,-9,1],np.float32)
    shine=unit(eye*.43+glint*.8+lip*.54)
    value+=(np.array([255,247,255],np.float32)-value)*shine[...,None]
    return quantize(value,rgb.dtype)


def guard_samples(image,baseline,box,masks,maps):
    # Mirror region_grade.samples exactly, including unchanged face pixels.
    h,w=image.shape[:2]
    step=max(1,int(np.ceil(np.sqrt(h*w/64000))))
    y,x=np.mgrid[step//2:h:step,step//2:w:step]
    ix=grid_indices(h)[y],grid_indices(w)[x]
    valid=(maps[0][ix]==FACE)&(maps[1][ix]>=128)
    if image.shape[2]==4:
        valid &= image[y,x,3]==np.iinfo(image.dtype).max
    y,x=y[valid],x[valid]
    check(len(y)>=64,"insufficient face samples")
    l,t,r,b=box
    inside=(x>=l)&(x<r)&(y>=t)&(y<b)
    m=np.zeros((len(y),len(AXES)),np.uint8)
    m[inside]=masks[y[inside]-t,x[inside]-l]
    return features(image[y,x,:3]),baseline[y,x,:3],m


def quality(guard,p):
    src,rgb,mask=guard
    return measure(features(mix(rgb,mask,p)),src,{"L50":[src["L50"],1]},True)


def objective(rgb,target,masks):
    # Sample each zone separately so a large cheek cannot overwhelm the lips.
    groups=[]
    for i,key in enumerate(AXES):
        if key=="shimmer":
            # Sample the cheeks independently of the random glint positions.
            y,x=np.nonzero((masks[:,:,1]>75)&(masks[:,:,2]==0))
        else:
            y,x=np.nonzero(masks[:,:,i]>25)
        if len(y)<16:
            continue
        keep=np.linspace(0,len(y)-1,min(4096,len(y)),dtype=int)
        ix=y[keep],x[keep]
        if i>=2:
            # Compare the upper tail of local highlight contrast. A darker
            # exposure and a different microglint position should not suppress it.
            radius=max(2,round(min(rgb.shape[:2])*(.005 if i==3 else .016)))
            offsets=np.array([[0,0],[1,0],[-1,0],[0,1],[0,-1]])*radius
            ix=tuple(np.clip(z[:,None]+offsets[:,j],0,rgb.shape[j]-1)
                     for j,z in enumerate(ix))
        groups.append((key,rgb[ix],target[ix].astype(np.float32),masks[ix]))

    def contrast(z):
        y=z.mean(axis=-1)
        return np.percentile(y[:,0]-y[:,1:].mean(axis=1),[75,90,97,99])
    check(groups,"no supported detail zones")

    def score(p):
        errors={}
        for key,a,b,m in groups:
            out=mix(a,m,p).astype(np.float32)
            if out.ndim==3:
                errors[key]=float(np.mean(np.abs(contrast(out)-contrast(b))))
            else:
                errors[key]=float(np.mean(np.abs(out-b)))
        return errors
    return score


def search(rgb,target,masks,guard):
    score=objective(rgb,target,masks)
    trials,seen=[],set()
    best=None
    def visit(p):
        nonlocal best
        key=tuple(p[k] for k in AXES)
        if key in seen:
            return
        seen.add(key)
        errors=score(p)
        review=quality(guard,p)
        loss=float(np.mean(list(errors.values())))+.018*sum((v/100)**2 for v in key)
        row=dict(parameters=p,loss=loss,zones=errors,guards=review["guards"],
                 delta_L50=review["delta_L50"],ab_drift=review["ab_drift"])
        trials.append(row)
        if not row["guards"] and (best is None or loss<best["loss"]-1e-7):
            best=row

    visit(ZERO.copy())
    check(best is not None,"base grade failed skin guard")
    for step in (20,5,1):
        for k in AXES:
            if k not in best["zones"]:
                continue
            current=best["parameters"]
            for n in range(-5,6):
                pos=current[k]+step*n
                if 0<=pos<=100:
                    visit({**current,k:pos})
    return best,trials
