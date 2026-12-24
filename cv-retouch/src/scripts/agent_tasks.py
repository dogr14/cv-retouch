"""Bounded, in-memory local drafts. All calls are serialized by Desk.lock."""
import base64
from io import BytesIO
import json
import time
import uuid

import task_bridge as bridge
import local_grade
from agent_commands import next_values
from region_grade import grid_indices
from retouch_core import check, np


def compare(before,after,grid):
    h,w=grid.shape
    height,width=before.shape[:2]
    xs=grid_indices(width)
    count=clipped=0
    for y in range(0,height,256):
        a,b=before[y:y+256],after[y:y+256]
        eligible=grid[np.ix_(grid_indices(height,y,y+len(a)),xs)]>0
        if a.shape[2]==4:
            check(np.array_equal(a[:,:,3],b[:,:,3]),"透明度发生变化")
            eligible&=a[:,:,3]==255
        diff=np.any(a[:,:,:3]!=b[:,:,:3],axis=2)
        check(not np.any(diff&~eligible),"检测到选区外变化，已拒绝修改")
        count+=int(diff.sum())
        if diff.any():
            rgb=b[:,:,:3][diff]
            clipped+=int(np.any((rgb==255)|(rgb==0),axis=1).sum())
    return count,clipped


class Task:
    def __init__(self,desk,data,proxy):
        check(set(data)-{"pipeline_revision"}=={"id","layers","mask","params"},"交接字段错误")
        key=data["id"]
        check(key in desk.items,"找不到交接照片")
        self.desk=desk
        self.proxy=proxy
        self.pipeline_revision=data.get("pipeline_revision")
        payload=dict(id=key,layers=data["layers"])
        if "pipeline_revision" in data:
            baseline=desk.pipeline(key).handoff(self.pipeline_revision,data["layers"])
            job,rows,excluded=desk.local_job(payload,baseline=baseline)
        else:
            job,rows,excluded=desk.local_job(payload)
        check(job["params"]==data["params"] and job["mask"]==data["mask"],"图层基准已改变，请重新保存选区")
        self.grid,info=rows[-1]
        check(not {"tool","color"}.intersection(info["adjust"]),"请为 Agent 新建普通调整层")
        self.key=key
        self.name=info["name"]
        self.selection=info["selection"]
        self.recipe=desk.selection_recipe(key)
        self.uid=uuid.uuid4().hex
        self.owner=uuid.uuid4().hex
        self.version=0
        self.history=[dict(dict.fromkeys(local_grade.RANGES,0),**info["adjust"])]
        self.requests={}
        self.frame,self.skin=desk.local_frame(job,excluded)
        for grid,entry in rows[:-1]:
            local_grade.apply(self.frame,grid,entry["adjust"],self.skin)
        self.cells=int(np.count_nonzero(self.grid))
        self.skin_cells=int(np.count_nonzero((self.grid>0)&(self.skin>0)))
        self.before=self.frame.copy() if any(self.history[0].values()) else self.frame
        if self.before is not self.frame:
            local_grade.apply(self.before,self.grid,self.history[0],self.skin)
        self.initial=self.encode(self.before)
        self.image=self.initial
        self.changed=self.clipped=0
        self.touch()

    def encode(self,frame):
        buf=BytesIO()
        self.proxy(frame,buf,2400)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def summary(self):
        prev=self.history[-2] if len(self.history)>1 else self.history[0]
        return dict(task=self.uid,id=self.key,photo=self.desk.items[self.key]["name"],
                    name=self.name,selection=self.selection,revision=self.version,
                    adjust=self.history[-1],start=self.history[0],undo=len(self.history)>1,
                    last_delta={k:v-prev[k] for k,v in self.history[-1].items() if v!=prev[k]},
                    cells=self.cells,skin_cells=self.skin_cells,changed=self.changed,
                    clipped=self.clipped,outside_changed=0)

    def touch(self):
        self.seen=time.monotonic()
        bridge.publish(self.desk.db,self.summary())
        self.published=self.seen

    def update(self,data,undo=False):
        check(isinstance(data,dict) and set(data)<={"expected_revision","request_id","plan","text"},"预览参数错误")
        token=data.get("request_id")
        check(isinstance(token,str) and 1<=len(token)<=80,"需要请求编号")
        payload=json.dumps([undo,data],sort_keys=True)
        if token in self.requests:
            check(self.requests[token]==payload,"请求编号已用于不同操作")
            return self.summary()
        self.verify(data)
        check(self.version<200,"请应用或取消后重新交接")
        if undo:
            check(len(self.history)>1,"没有可撤回的调整")
            history=self.history[:-1]
        else:
            history=self.history+[next_values(data,self.history)]
            if history[-1]["smooth"]!=self.history[-1]["smooth"]:
                check(self.skin_cells>0,"该选区没有可磨皮的肤质权重")
        result=self.frame.copy()
        local_grade.apply(result,self.grid,history[-1],self.skin)
        count,clipped=compare(self.before,result,self.grid)
        image=self.encode(result) if count else self.initial
        self.changed,self.clipped,self.image=count,clipped,image
        self.history=history
        self.version+=1
        self.requests[token]=payload
        self.touch()
        return self.summary()

    def verify(self,data):
        v=data.get("expected_revision")
        check(type(v) is int and v==self.version,"草稿已变化，请读取最新版本")
        check(self.recipe==self.desk.selection_recipe(self.key),"照片配方已变化，请重新交接")


class Tasks:
    def __init__(self,desk,proxy):
        self.desk=desk
        self.proxy=proxy
        self.live={}
        bridge.initialize(desk.db)

    def expire(self):
        for key,t in list(self.live.items()):
            if time.monotonic()-t.seen>bridge.TTL:
                self.close(key)

    def close(self,key):
        bridge.drop(self.desk.db,key)
        del self.live[key]

    def dispatch(self,key,action,data):
        self.expire()
        if action=="active":
            return [t.summary() for t in self.live.values()]
        if action=="create":
            check(len(self.live)<2,"最多同时交接两个选区，请先结束旧任务")
            task=Task(self.desk,data,self.proxy)
            self.live[task.uid]=task
            return dict(task.summary(),owner=task.owner,image=task.image)
        task=self.live.get(key)
        check(task is not None,"任务已结束或过期，请重新交接")
        if action=="preview":
            return task.update(data)
        check(data.get("owner")==task.owner,"仅交接页面可确认")
        if action=="poll":
            task.seen=time.monotonic()
            bridge.receive(self.desk.db,key,task.update)
            if task.seen-task.published>10:
                task.touch()
            out=task.summary()
            if data.get("since")!=task.version:
                out["image"]=task.image
            return out
        check(action=="resolve","无效任务操作")
        op=data.get("action")
        if op=="undo":
            return task.update({k:data.get(k) for k in ("request_id","expected_revision")},True)
        check(op in ("apply","cancel"),"无效任务操作")
        if op=="apply":
            task.verify(data)
            check(task.changed>0,"当前草稿对像素没有影响")
        result=dict(task.summary(),action=op)
        if op=="apply" and task.pipeline_revision is not None:
            result["pipeline"]=self.desk.pipeline(task.key).accept(task)
        self.close(key)
        return result
