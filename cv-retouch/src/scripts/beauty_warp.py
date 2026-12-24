"""Landmark-relative, single-resample geometry for the portrait review engine."""
import cv2
import numpy as np

from retouch_core import check, number


FACE={"eye_size":10,"eye_spacing":4,"outer_canthus_lift":6,"nose_width":6,
      "mouth_width":5,"lip_height":8,"jaw_width":6,"cheek_width":5,"chin_length":5}
BODY={"neck_length":8,"neck_width":6,"shoulder_width":5,"waist_width":8,"upper_arm_width":6}
LIMITS={**FACE,**BODY}


def validate(args):
    check("adjust" in args and args.keys()<={"adjust","silhouette"},"beauty requires adjust")
    check(type(args.get("silhouette",False)) is bool,"silhouette must be boolean")
    values=args["adjust"]
    check(isinstance(values,dict) and 0<len(values)<=len(LIMITS),"expected beauty adjustments")
    for key,value in values.items():
        check(key in LIMITS,"unknown beauty adjustment")
        number(value,-LIMITS[key],LIMITS[key],key)
    if args.get("silhouette"):
        check(values.keys()<=BODY.keys() and any(values.values()),"外轮廓模板需要有效的身体参数")


def needs_pose(step):
    return step.get("op")=="beauty" and any(step["adjust"].get(k) for k in BODY)


def unit(vec):
    length=float(np.linalg.norm(vec))
    check(length>=4,"关键点间距过小，无法确定局部方向")
    return np.asarray(vec)/length,length


def perp(axis):
    return np.array([-axis[1],axis[0]])


def limb_locks(locked,pose,adjust):
    """Pin detected hands and forearms crossing the torso in native coordinates."""
    xy,scores=pose
    span=np.linalg.norm(xy[5]-xy[6])
    extent=np.array(locked.shape[::-1])-1
    def reliable(i):
        return scores[i]>=.3 and (xy[i]>=0).all() and (xy[i]<=extent).all()
    for elbow,start in ((7,91),(8,112)):
        wrist=elbow+2
        if reliable(elbow) and reliable(wrist):
            a,b=np.rint(xy[[elbow,wrist]]).astype(np.int32)
            cv2.line(locked,a,b,255,max(2,round(.19*span)))
        if adjust.get("waist_width") and not adjust.get("upper_arm_width") and reliable(elbow):
            a,b=np.rint(xy[[elbow-2,elbow]]).astype(np.int32)
            cv2.line(locked,a,b,255,max(2,round(.26*span)))
        ids=[i for i in range(start,min(start+21,len(xy))) if reliable(i)]
        if len(ids)>=4:
            hand=cv2.convexHull(np.rint(xy[ids]).astype(np.int32))
            cv2.fillConvexPoly(locked,hand,255)
            cv2.polylines(locked,[hand],True,255,max(2,round(.045*span)))


def outer_edge(alpha,centers,outward,span,near,far):
    """Median visible boundary across parallel cross sections, in shoulder widths."""
    t=np.linspace(0,far+.05,193)
    rays=centers[:,None,:]+t[None,:,None]*span*outward
    x,y=np.rint(rays).astype(np.int32).transpose(2,0,1)
    h,w=alpha.shape
    valid=(x>=0)&(x<w)&(y>=0)&(y<h)
    a=alpha[y.clip(0,h-1),x.clip(0,w-1)]
    # Require a continuous interior and open space outside, not an alpha pinhole.
    pad=max(1,round(.035/t[1]))
    middle=np.arange(pad,len(t)-pad)
    crossing=valid[:,middle-pad]&valid[:,middle+pad]&(a[:,middle]>=128)&(a[:,middle+1]<128)
    crossing &= (a[:,middle-pad]>=128)&(a[:,middle+pad]==0)
    crossing &= (t[middle]>=near)&(t[middle]<=far)
    visible=crossing.any(axis=1)
    if visible.sum()*2<len(centers):
        return None
    return float(np.median(t[middle[crossing[visible].argmax(axis=1)]]))


class Field:
    """A group of local inverse maps, evaluated against the same source coordinates."""
    warp=True

    def pushes(self,alpha,moves):
        """Place a compact inverse translation at each requested destination."""
        for move in moves:
            start,end=np.asarray([move["start"],move["end"]])*self.extent
            radius=move["radius"]*min(alpha.shape)
            r=max(2,round(radius*.15))
            x,y=np.rint(start).astype(int)
            patch=alpha[max(0,y-r):y+r+1,max(0,x-r):x+r+1]
            check(patch.min()<128<=patch.max(),"推移起点应靠近可见的透明轮廓")
            self.add("liquify",end,np.array([1.,0.]),radius,radius,shift=start-end,plateau=0)

    def __init__(self,shape,landmarks=None,pose=None,values=None,*,alpha=None,moves=None):
        self.zones=[]
        self.guard=2
        self.extent=np.array(shape[::-1])-1
        if moves is not None:
            check(values is None and alpha is not None,"expected contour pushes only")
            self.pushes(alpha,moves)
            return
        validate({"adjust":values})
        self.values={k:v/100 for k,v in values.items() if v}
        if not self.values:
            return
        pts=None
        if self.values.keys() & (FACE.keys()|{"neck_width","neck_length"}):
            pts=np.asarray(landmarks,dtype=float)
            check(pts.shape==(68,2) and np.isfinite(pts).all() and (pts>=0).all() and (pts<=1).all(),
                  "模板需要已定位的 68 个面部关键点")
            pts=pts*self.extent
        if self.values.keys() & FACE.keys():
            self.face(pts)
        if self.values.keys() & BODY.keys():
            check(pose is not None,"缺少身体关键点")
            self.body(pts,*pose,alpha=alpha)

    def add(self,key,center,axis,rx,ry,shift=(0,0),scale=(0,0),plateau=.25):
        # u/v are coordinates in the target's own frame, in native pixels.
        check(min(rx,ry)>=2 and (center>=0).all() and (center<=self.extent).all(),
              key+" 部位太小或位于画面外")
        bbox=np.abs(axis)*rx+np.abs(perp(axis))*ry
        limit=np.linalg.norm(shift)+max(abs(scale[0])*rx,abs(scale[1])*ry)
        self.guard=max(self.guard,int(np.ceil(2.5*limit)))
        self.zones.append((center-bbox,center+bbox,center,axis,rx,ry,shift,scale,plateau))

    def face(self,pts):
        axis,span=unit(pts[16]-pts[0])
        down=perp(axis)
        check(span>=32 and (pts[8]-pts[0])@down>span*.18,"脸部角度或大小不适合自动液化")
        if self.values.keys() & {"eye_size","eye_spacing","outer_canthus_lift"}:
            k=1/(1+self.values.get("eye_size",0))-1
            centers=[(pts[i]+pts[i+3])*.5 for i in (36,42)]
            eye_axis,gap=unit(centers[1]-centers[0])
            check(eye_axis@axis>.65,"双眼连线方向不可靠")
            for center,i,corner,sign in zip(centers,(36,42),(36,45),(-1,1)):
                horizontal,width=unit(pts[i+3]-pts[i])
                check(.065*span<width<.38*span and gap>1.12*width,"双眼定位不可靠")
                radius=min(.91*width,.47*gap)
                if k:
                    self.add("eye_size",center,horizontal,radius,.71*width,scale=(k,k),plateau=.52)
                if "eye_spacing" in self.values:
                    shift=-sign*.5*gap*self.values["eye_spacing"]
                    check(abs(shift)<radius*.15,"眼距调整超出眼部可用范围")
                    self.add("eye_spacing",center,eye_axis,radius,.71*width,shift=(shift,0),plateau=.60)
                if "outer_canthus_lift" in self.values:
                    self.add("outer_canthus_lift",pts[corner],horizontal,.46*width,.45*width,
                             shift=(0,width*self.values["outer_canthus_lift"]),plateau=.14)
        if "nose_width" in self.values:
            across,width=unit(pts[35]-pts[31])
            center=(pts[35]+pts[31])*.5
            check(.08*span<width<.34*span and across@axis>.65,"鼻翼定位不可靠")
            clearance=(pts[51]-center)@perp(across)
            check(clearance>.23*width,"鼻翼与上唇间距不足")
            k=1/(1+self.values["nose_width"])-1
            self.add("nose_width",center,across,.88*width,min(.56*width,.95*clearance),
                     scale=(k,0),plateau=.59)
        if self.values.keys() & {"mouth_width","lip_height"}:
            across,width=unit(pts[54]-pts[48])
            center=(pts[51]+pts[57])*.5
            height=(pts[57]-pts[51])@perp(across)
            check(.13*span<width<.55*span and across@axis>.65 and .09*width<height<.75*width,
                  "唇部定位不可靠或张口过大")
            clearance=min((center-pts[33])@perp(across),(pts[8]-center)@perp(across))
            check(clearance>.68*height,"唇部与鼻底或下巴间距不足")
            kx=1/(1+self.values.get("mouth_width",0))-1
            ky=1/(1+self.values.get("lip_height",0))-1
            self.add("lips",center,across,.82*width,min(.93*clearance,1.18*height),
                     scale=(kx,ky),plateau=.60)
        for key,index in (("cheek_width",2),("jaw_width",5)):
            if key not in self.values:
                continue
            a,b=pts[index],pts[16-index]
            width=(b-a)@axis
            check(width>.32*span,"脸部轮廓定位不可靠")
            for sign,p in ((-1,a),(1,b)):
                shift=-sign*.5*width*self.values[key]
                self.add(key,p,axis,.285*span,.26*span,shift=(shift,0))
        if "chin_length" in self.values:
            length=(pts[8]-(pts[36]+pts[45])*.5)@down
            gap=(pts[8]-pts[57])@down
            check(gap>.06*span and length>.26*span,"下巴或嘴部定位不可靠")
            self.add("chin_length",pts[8],axis,.30*span,min(.29*span,.96*gap),
                     shift=(0,-length*self.values["chin_length"]),plateau=.16)

    def body(self,pts,xy,scores,*,alpha=None):
        xy=np.asarray(xy,dtype=float)
        scores=np.asarray(scores,dtype=float)
        check(xy.ndim==2 and xy.shape[1]==2 and len(xy)>=13 and scores.shape==(len(xy),),"身体点位格式错误")

        def joint(i,name,threshold=.30):
            p=xy[i]
            check(scores[i]>=threshold and np.isfinite(scores[i]) and (p>=0).all() and (p<=self.extent).all(),
                  name+"关键点不可靠或位于画面外")
            return p

        a,b=sorted([joint(i,"肩部") for i in (5,6)],key=lambda p:p[0])
        across,width=unit(b-a)
        shoulder=(a+b)*.5
        down=perp(across)
        check(across[0]>.75 and width>.075*min(self.extent),"肩线角度或大小不适用")
        if self.values.keys() & {"neck_length","neck_width"}:
            chin=pts[8]
            gap=(shoulder-chin)@down
            check(.09*width<gap<.68*width and abs((chin-shoulder)@across)<.36*width,
                  "下巴与肩线的相对位置不适合调整颈部")
            # Shift the shoulder line locally. The upper rim ends at the chin;
            # the lower rim fades back into the torso, keeping the head stationary.
            base=chin+gap*down
            if "neck_length" in self.values:
                self.add("neck_length",base,across,.83*width,gap,
                         shift=(0,-gap*self.values["neck_length"]),plateau=.26)
            if "neck_width" in self.values:
                k=1/(1+self.values["neck_width"])-1
                self.add("neck_width",chin+gap*.5*down,across,.37*width,gap*.50,
                         scale=(k,0),plateau=.40)
        if "shoulder_width" in self.values:
            for sign,p in ((-1,a),(1,b)):
                self.add("shoulder_width",p,across,.36*width,.31*width,
                         shift=(-sign*width*.5*self.values["shoulder_width"],0))
        if "waist_width" in self.values:
            hips=(joint(11,"髋部",.25)+joint(12,"髋部",.25))*.5
            vertical,height=unit(hips-shoulder)
            check(.62*width<height<2.6*width and vertical@down>.72,"躯干姿态不适合自动收腰")
            if alpha is not None:
                samples=shoulder+np.linspace(.53,.69,11)[:,None]*(hips-shoulder)
                visible=[outer_edge(alpha,samples,sign*perp(vertical),width,.17,.64)
                         for sign in (-1,1)]
                check(any(d is not None for d in visible),"腰线被遮挡或超出定位范围，请检查衣袖和手臂")
            k=1/(1+self.values["waist_width"])-1
            self.add("waist_width",shoulder+.61*(hips-shoulder),-perp(vertical),
                     .76*width,.32*height,scale=(k,0),plateau=.49)
        if "upper_arm_width" in self.values:
            k=1/(1+self.values["upper_arm_width"])-1
            count=len(self.zones)
            for i in (5,6):
                arm=joint(i+2,"肘部")-xy[i]
                vertical,length=unit(arm)
                check(.34*width<length<1.75*width,"上臂投影过短或姿态不适用")
                if alpha is not None:
                    # The shoulder/elbow axis may run well inside the visible arm.
                    # Anchor the field to the measured side, leaving the torso still.
                    side=perp(vertical)
                    if (xy[i]-shoulder)@side<0:
                        side=-side
                    samples=xy[i]+np.linspace(.24,.60,11)[:,None]*arm
                    edge=outer_edge(alpha,samples,side,width,.045,.36)
                    if edge is None:
                        continue
                    offset=np.clip(edge-.145,0,.16)
                    center=xy[i]+arm*.44+side*(offset*width)
                    self.add("upper_arm_width",center,side,.29*width,.43*length,
                             scale=(k,0),plateau=.59)
                    continue
                self.add("upper_arm_width",xy[i]+arm*.51,-perp(vertical),.21*width,.47*length,
                         scale=(k,0),plateau=.41)
            check(len(self.zones)>count,"上臂外缘被遮挡或超出定位范围，请检查衣袖和手臂")

    def overlaps(self,x,y,width,height):
        return any(lo[0]<x+width and lo[1]<y+height and hi[0]>=x and hi[1]>=y
                   for lo,hi,*_ in self.zones)

    def support(self,mask):
        """Conservative raster bounds for the independently audited alpha channel."""
        mask.fill(0)
        for _,_,center,axis,rx,ry,*_ in self.zones:
            angle=np.degrees(np.arctan2(axis[1],axis[0]))
            cv2.ellipse(mask,tuple(np.rint(center).astype(int)),(round(rx)+2,round(ry)+2),
                        angle,0,360,255,-1)

    def displace(self,xx,yy,lock_weight):
        dx=np.zeros_like(xx)
        dy=np.zeros_like(yy)
        for lo,hi,center,axis,rx,ry,shift,scale,plateau in self.zones:
            if hi[0]<xx[0,0] or hi[1]<yy[0,0] or lo[0]>xx[0,-1] or lo[1]>yy[-1,0]:
                continue
            a,b=float(axis[0]),float(axis[1])
            x,y=xx-float(center[0]),yy-float(center[1])
            u,v=x*a+y*b,y*a-x*b
            r2=(u/float(rx))**2+(v/float(ry))**2
            t=np.clip((1-r2)/(1-plateau**2),0,1)
            gain=t*t*(3-2*t)
            du=(float(shift[0])+float(scale[0])*u)*gain
            dv=(float(shift[1])+float(scale[1])*v)*gain
            dx+=a*du-b*dv
            dy+=b*du+a*dv
        xx+=dx*lock_weight
        yy+=dy*lock_weight

    def apply_color(self,*args):
        # Geometry-only participant in the shared tiled warp.
        pass

