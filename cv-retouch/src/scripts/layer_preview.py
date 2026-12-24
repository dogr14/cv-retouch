"""Read-only native-pixel tool preview. Called under the owning desk lock."""
import base64
from io import BytesIO
import uuid

import cv2
import numpy as np

import local_grade
from retouch_core import check


def focus(grid,w,h):
    # Centre on an actual selected cell even for disconnected or hollow masks.
    peak=int(grid.max())
    check(peak>0,"未选中可调整的区域")
    mask=(grid>=max(1,peak//2)).astype(np.uint8)
    moments=cv2.moments(mask)
    x=round(moments["m10"]/moments["m00"])
    y=round(moments["m01"]/moments["m00"])
    if not mask[y,x]:
        ys,xs=np.nonzero(mask)
        i=np.argmin((xs-x)**2+(ys-y)**2)
        x,y=int(xs[i]),int(ys[i])
    left=max(0,min(w-512,int((x+.5)*w/1024)-256))
    top=max(0,min(h-512,int((y+.5)*h/1024)-256))
    return left,top,min(w,left+512),min(h,top+512)


class Window:
    def __init__(self,desk,flow,view,data,scope):
        self.scope=scope
        self.token=uuid.uuid4().hex
        job=flow.job(view)
        excluded=desk.exclusion(job)
        layers=view["layers"]
        index=data.get("index")
        if index is None:
            check(len(layers)<local_grade.MAX_LAYERS,"已达 8 层")
            index=len(layers)
            raw=base64.b64decode(data["weights"],validate=True)
            check(len(raw)==1024**2,"无效选区")
            grid=np.frombuffer(raw,np.uint8).reshape(1024,1024).copy()
        else:
            check(type(index) is int and 0<=index<len(layers) and "tool" in layers[index]["adjust"],
                  "无效工具层")
            _,grid=desk.selection(flow.key,layers[index]["selection"])
        if excluded is not None:
            grid[excluded]=0
        self.grid=grid
        self.radius=None

        def rows(nodes):
            active=flow.enabled({"layers":nodes})
            if not active:
                return []
            return desk.local_job(dict(id=flow.key,layers=active),baseline=job)[1]

        before=rows(layers[:index])
        self.after=rows(layers[index+1:])
        # These layers don't change while the tool sliders move.
        for i,(mask,info) in enumerate(self.after):
            p=info["adjust"]
            if p.get("feather"):
                ready=local_grade.inward_feather(mask,p["feather"])
                self.after[i]=(ready,dict(info,adjust=dict(p,feather=0)))
        check(grid.any(),"选区为空或已全部保护")
        frame,self.skin=desk.local_frame(job,excluded)
        h,w=frame.shape[:2]
        self.box=focus(grid,w,h)
        l,t,r,b=self.box
        # Each blur needs neighbouring source pixels. Include enough for all
        # dependent passes, including sculpt (max radius 50) and Gaussian (40).
        pad=42
        for _,info in before+self.after:
            p=info["adjust"]
            if "face_slim" in p:
                pad=max(h,w)  # Frozen landmarks are in native, oriented coordinates.
            if p.get("tool") in ("high_pass","blur","unsharp") or p.get("smooth") or p.get("sculpt"):
                pad+=50
        x,y=max(0,l-pad),max(0,t-pad)
        self.window=(h,w,y,x)
        self.crop=np.s_[t-y:b-y,l-x:r-x]
        self.base=frame[y:b+pad,x:r+pad].copy()
        self.stack(self.base,before)

    def stack(self,frame,rows):
        for mask,info in rows:
            local_grade.apply(frame,mask,info["adjust"],self.skin,window=self.window)

    def render(self,adjust):
        frame=self.base.copy()
        if adjust is not None:
            if self.radius!=adjust["feather"]:
                self.feathered=local_grade.inward_feather(self.grid,adjust["feather"])
                self.radius=adjust["feather"]
            local_grade.apply(frame,self.feathered,dict(adjust,feather=0),self.skin,window=self.window)
        self.stack(frame,self.after)
        return frame[self.crop]


def preview(desk,data,proxy):
    adjust=data["adjust"]
    local_grade.validate_tool(adjust)
    flow=desk.pipeline(data["id"])
    state=flow.current(data.get("revision"))
    scope=(flow.scope,state["revision"],data.get("index"),desk.layer_stamp(flow.key))
    window=desk.tool_window
    if "token" in data:
        if not window or window.scope!=scope or data["token"]!=window.token:
            return dict(expired=True)
    else:
        window=Window(desk,flow,flow.view(state),data,scope)
        desk.tool_window=window

    def jpeg(p):
        buf=BytesIO()
        proxy(window.render(p),buf,512)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    result=dict(image=jpeg(adjust),token=window.token,box=window.box)
    if "token" not in data:
        result["before"]=jpeg(None)
    return result
