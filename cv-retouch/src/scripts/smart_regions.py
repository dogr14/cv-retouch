"""Editable 1024-grid selections. Never mutate the frozen parsing or recipe."""
from types import SimpleNamespace

from retouch_core import check, cv2, np
from retouch import display, load, metadata
from parts_gpu import locate, selection_spec, crop_bounds
from sam_gpu import predict_mask
from portrait_masks import SIZE, guided
from style_m14 import frozen, VERSION

PARTS={"lips":"嘴唇","eyes":"双眼","brows":"眉毛","left_hand":"左手","right_hand":"右手",
       "arms":"手臂皮肤","legs":"腿部皮肤","face":"面部皮肤","body":"身体皮肤",
       "hair":"头发","clothes":"服装","accessories":"配饰","point":"点选物体"}
LABELS={"hair":1,"body":2,"face":3,"clothes":4,"accessories":5}
GPU="RTX 2060"


def validate(data):
    check(set(data)<={"id","part","point","negative","mask","candidate"},"未知选区字段")
    part=data.get("part")
    check(isinstance(part,str) and part in PARTS,"请选择分区")
    pts,neg=data.get("point",[]),data.get("negative",[])
    if part!="point":
        check(not set(data).intersection(("point","negative","candidate")),"自动分区无需提示点")
        return
    check(isinstance(pts,list) and isinstance(neg,list) and pts and len(pts)+len(neg)<=16,
          "请给出至少一个选中点，合计不超过 16 个点")
    for p in pts+neg:
        check(isinstance(p,list) and len(p)==2 and all(type(v) in (float,int) and 0<=v<=1 for v in p),
              "提示点需要 0–1 归一化坐标")
    if "candidate" in data:
        check(type(data["candidate"]) is int and 0<=data["candidate"]<=2,"候选编号应为 0–2")


class Frame:
    """One bounded in-memory frame per desk, serialized by the desk lock."""
    def __init__(self,source,recipe):
        rec,(self.ids,_)=frozen(recipe,metadata(source)[0],VERSION)
        self.landmarks=rec["landmarks"]
        self.mode=rec["mode"]
        self.native_size=(rec["source"]["width"],rec["source"]["height"])
        photo=load(source,True)
        self.rgb=np.asarray(display(photo))
        self.scale=np.array(photo.shape[1::-1])-1
        check(self.scale.min()>0,"照片过窄，请改用画笔")
        self.alpha=photo[:,:,3] if photo.shape[2]==4 else None
        self.guide=cv2.resize(self.rgb,(SIZE,SIZE))
        self.opaque=(cv2.resize(self.alpha,(SIZE,SIZE),interpolation=cv2.INTER_AREA)==255
                     if self.alpha is not None else None)
        self.pose=None
        self.features=None
        self.last=None

    def run(self,name,key,compute):
        # The SAM decoder is cheap relative to the encoder. Cache one crop only.
        if name=="sam":
            if self.last is None or self.last[0]!=key:
                self.last=(key,compute())
            return self.last[1]
        if self.features is None or self.features[0]!=key:
            self.features=(key,compute())
        return self.features[1]

    def joints(self):
        if self.pose is None:
            xy,scores,_=locate(self.rgb,self.alpha,GPU)
            self.pose=xy,scores
        return self.pose

    def prompt(self,points,negative,box=None,candidate=None):
        a,b=(crop_bounds(box,self.scale) if box else (np.zeros(2,int),self.scale))
        def relative(pts):
            return ((np.asarray(pts)*self.scale-a)/(b-a)).clip(0,1).tolist() if len(pts) else []
        opt=SimpleNamespace(point=relative(points),negative=relative(negative),gpu=GPU,
                            candidate=candidate,box=None)
        if box:
            opt.box=np.array(relative(np.reshape(box,(2,2)))).ravel().tolist()
        logits,run=predict_mask(opt,self.rgb[a[1]:b[1]+1,a[0]:b[0]+1],self)
        x,y=np.floor(a/self.scale*SIZE).astype(int)
        r,s=np.ceil(b/self.scale*SIZE).astype(int)
        probs=cv2.resize(logits,(int(r-x),int(s-y)))
        probs=1/(1+np.exp(-np.clip(probs,-20,20)))
        smooth=guided(self.guide[y:s,x:r],probs[:,:,None],radius=3)[:,:,0]
        result=np.zeros((SIZE,SIZE),np.uint8)
        result[y:s,x:r]=np.rint(np.clip((smooth-.35)/.3,0,1)*255).astype(np.uint8)
        if box:
            l,t,r,b=np.rint(np.array(box)*SIZE).astype(int)
            result[:t]=0
            result[b:]=0
            result[:,:l]=0
            result[:,r:]=0
        return result,dict(model=run["model"],candidate=run["candidate"],box=box)

    def matched(self,points,box,prior):
        # Rank the three proposals against the anatomical outline. The decoder runs once.
        best=None
        for i in range(3):
            grid,info=self.prompt(points,[],box,i)
            region=grid>=128
            overlap=np.count_nonzero(region&prior)/max(1,np.count_nonzero(region|prior))
            if best is None or overlap>best[0]:
                best=(overlap,grid,info)
        score,grid,info=best
        check(score>=.20,"候选和关键点不吻合，请改用点选")
        return grid,dict(info,overlap=round(score,3))

    def face_parts(self,part):
        f=np.asarray(self.landmarks)
        check(f.shape==(68,2) and np.isfinite(f).all(),"面部定位不可用，请改用点选")
        if part=="brows":
            return eyebrows(f),dict(model="眉部关键点")
        result=np.zeros_like(self.ids)
        picks=[]
        mouth=part=="lips"
        for start in ([48] if mouth else [36,42]):
            pts=f[start:start+(12 if mouth else 6)]
            lo,hi=pts.min(0),pts.max(0)
            pad=(hi-lo)*[.24,.65]
            box=np.clip(np.r_[lo-pad,hi+pad],0,1).tolist()
            poly=np.zeros_like(self.ids)
            cv2.fillPoly(poly,[np.rint(pts*(SIZE-1)).astype(np.int32)],1)
            check(poly.sum()>=20,"五官区域过小，请手动选区")
            points=[f[62],f[66]] if mouth else [pts.mean(0)]
            grid,info=self.matched(points,box,poly>0)
            # Suppress spill onto eyeshadow or the philtrum without hard-clipping
            # to the landmark polygon when the face is rotated.
            margin=max(2.,(hi[0]-lo[0])*SIZE*.105)
            dist=cv2.distanceTransform(1-poly,cv2.DIST_L2,5)
            grid=np.rint(grid*np.clip(1.35-dist/margin,0,1)).astype(np.uint8)
            if mouth:
                # Limit spill into skin using local lip chroma where it differs from the surroundings.
                red=self.guide[:,:,0].astype(np.float32)-self.guide[:,:,1]
                halo=cv2.dilate(poly,np.ones((15,15),np.uint8))>0
                inside=float(np.percentile(red[poly>0],70))
                outside=float(np.median(red[halo&(poly==0)]))
                if inside-outside>12:
                    grid=np.rint(grid*np.clip((red-outside+4)/(inside-outside),0,1)).astype(np.uint8)
                inner=np.rint(f[60:68]*(SIZE-1)).astype(np.int32)
                if cv2.contourArea(inner)>poly.sum()*.075:
                    cv2.fillPoly(grid,[inner],0)
            result=np.maximum(result,grid)
            picks.append(info["candidate"])
        return result,dict(model="SAM 2.1 + 面部关键点",candidates=picks)

    def propose(self,data,excluded=None):
        validate(data)
        part=data["part"]
        if part in LABELS:
            weights=soft(self.ids==LABELS[part])
            info=dict(model="frozen")
        elif part in ("eyes","lips","brows"):
            weights,info=self.face_parts(part)
        elif part in ("arms","legs"):
            weights=limbs(self.ids,part,self.joints(),self.scale)
            info=dict(model="RTMPose + frozen skin")
        elif part.endswith("_hand"):
            spec=selection_spec(part,{},self.joints(),self.scale)
            start=91 if part=="left_hand" else 112
            joints=self.joints()[0][start:start+21]/self.scale
            prior=np.zeros_like(self.ids)
            cv2.fillConvexPoly(prior,cv2.convexHull(np.rint(joints*(SIZE-1)).astype(np.int32)),1)
            weights,info=self.matched(spec["points"],spec["box"],prior>0)
            # Hands may be missing from the original semantic skin mask. Suppress
            # low-chroma fabric only if the confirmed palm has a warm cast.
            red=self.guide[:,:,0].astype(np.float32)-self.guide[:,:,2]
            core=(prior>0)&(weights>=128)
            warmth=float(np.median(red[core]))
            if warmth>18:
                weights=np.rint(weights*np.clip((red-1)/(.45*warmth),0,1)).astype(np.uint8)
            info.update(confidence=spec["confidence"],point=spec["points"])
        else:
            weights,info=self.prompt(data["point"],data.get("negative",[]),candidate=data.get("candidate"))
        if self.opaque is not None:
            weights[~self.opaque]=0
        if excluded is not None:
            weights[excluded]=0
        check(np.count_nonzero(weights)>=4,"未得到有效选区，请检查保护层或改用点选")
        if part=="point":
            def hit(p):
                x,y=np.minimum((np.asarray(p)*SIZE).astype(int),SIZE-1)
                return weights[y,x]>=128
            check(all(hit(p) for p in data["point"]) and not any(hit(p) for p in data.get("negative",[])),
                  "蒙版与提示点不符，请换候选、移动点或检查保护层")
        return weights,dict(info,part=part,pixels=int(np.count_nonzero(weights)))


def soft(mask):
    dist=cv2.distanceTransform(mask.astype(np.uint8),cv2.DIST_L2,5)
    return np.rint(255*np.minimum(1,dist/1.7)).astype(np.uint8)


def eyebrows(pts):
    pts=np.rint(pts*(SIZE-1)).astype(np.int32)
    mask=np.zeros((SIZE,SIZE),np.uint8)
    width=max(1,round(np.linalg.norm(pts[16]-pts[0])*.028))
    for i in (17,22):
        cv2.polylines(mask,[pts[i:i+5]],False,1,width)
    return soft(mask)


def limbs(ids,part,pose,scale):
    xy,scores=pose
    mask=np.zeros_like(ids)
    for root in ((5,6) if part=="arms" else (11,12)):
        for i in (root,root+2):
            j=i+2
            if min(scores[i],scores[j])<.23:
                continue
            p,q=xy[[i,j]]/scale
            if not np.all((p>=0)&(p<=1)&(q>=0)&(q<=1)):
                continue
            u,v=np.rint(np.stack((p,q))*(SIZE-1)).astype(int)
            width=int(np.clip(np.linalg.norm(u-v)*(.55 if part=="arms" else .64),18,136))
            cv2.line(mask,u,v,1,width)
    if part=="legs":
        # Partial limbs often have only one reliable distal joint. Expand within
        # its skin component below the hips, keeping the wrists out.
        lower=(ids==2).astype(np.uint8)
        lower[:int(np.clip(xy[11:13,1].mean()/scale[1]-.035,0,1)*SIZE)]=0
        for start in (91,112):
            if scores[start:start+21].mean()>.25:
                hand=np.rint(xy[start:start+21]/scale*(SIZE-1)).astype(np.int32)
                cv2.fillConvexPoly(lower,cv2.convexHull(hand),0)
        _,components=cv2.connectedComponents(lower)
        for i in (13,14,15,16):
            x,y=np.rint(xy[i]/scale*(SIZE-1)).astype(int)
            if scores[i]>=.25 and 0<=x<SIZE and 0<=y<SIZE and components[y,x]:
                mask[components==components[y,x]]=1
        mask&=lower
    check(mask.any(),"肢体定位不可靠，请改用点选")
    return soft((mask>0)&(ids==2))
