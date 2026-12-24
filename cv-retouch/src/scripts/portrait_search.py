"""M1.7. Single-photo deterministic skin search on the native export sampling grid."""
from pathlib import Path
from types import SimpleNamespace
import time
import uuid
import numpy as np
import pearl_core as base
import style_m14 as m14
from style_m12 import style_for
from region_grade import features, make_goal, measure
from retouch import check, load, metadata, write_json
from style import notebook
from style_core import digest
from project_paths import PROCESSED

VERSION="m1.7"
STUDY=PROCESSED/"m12-study-01"
STYLES={"common":STUDY/"common"/"style.json",
        **{f"ref{i}":STUDY/f"fit{i}"/"style.json" for i in range(1,6)}}
CONTROLS=("rose","pearl","sculpt","body","depth","blush")


def profile(params):
    return dict(engine=m14.VERSION,base={k:params[k] for k in base.DEFAULT},
                parameters={k:params[k] for k in m14.AXES},approved_by_user=False)


def prepare(image,maps,rec,params,detail):
    h,w=image.shape[:2]
    step=max(1,int(np.ceil(np.sqrt(h*w/64000))))
    rows=[]
    base.render(image,maps,rec["landmarks"],rec["mode"],profile(params)["base"],probe=(step,rows))
    check(rows,"未找到可调整的皮肤样本，请检查保护层")
    y,x,*terms=[np.concatenate(values) for values in zip(*rows)]
    masks=np.zeros((len(y),5),np.uint8)
    if detail is not None:
        l,t,r,b=rec["crop"]
        inside=(x>=l)&(x<r)&(y>=t)&(y<b)
        masks[inside]=detail[y[inside]-t,x[inside]-l]
    return y,x,terms,masks


def evaluate_pixels(terms,masks,p):
    rgb=base.finish(*terms,p)
    return m14.mix(rgb,masks,p)


def goals_for(terms,pooled):
    targets={}
    for name,select in (("face_skin",terms[-1]),("body_skin",~terms[-1])):
        if select.sum()<64:
            continue
        source=features(terms[0][select].astype(np.uint8))
        goals={}
        if name in pooled:
            region=pooled[name]
            goals,warnings=make_goal(name,source,region["median"])
            if "ambiguous_skin_lighting" in warnings:
                goals={}
            else:
                for k,(target,scale) in goals.items():
                    spread=region["iqr"][k]
                    confidence=1/(1+spread/(15 if k.startswith("L") else 6))
                    goals[k]=[source[k]+(target-source[k])*confidence,scale]
        targets[name]=dict(source=source,goals=goals)
    check(any(row["goals"] for row in targets.values()),"有效肤色样本不足，无法可靠匹配参考风格")
    return targets


def optimize(terms,masks,initial,pooled,radius):
    check(type(radius) is int and 1<=radius<=40,"搜索半径须为 1–40 的整数")
    targets=goals_for(terms,pooled)
    axes=list(CONTROLS[:3])
    if "body_skin" in targets:
        axes.append("body")
    if "face_skin" in targets:
        axes.extend(k for i,k in enumerate(("depth","blush")) if masks[:,i].any())
    trials=[]
    seen={}
    def score(p):
        key=tuple(p[k] for k in axes)
        if key in seen:
            return seen[key]
        rgb=evaluate_pixels(terms,masks,p)
        losses=[]
        guards=[]
        for name,row in targets.items():
            select=terms[-1] if name=="face_skin" else ~terms[-1]
            goal=row["goals"]
            src=row["source"]
            stats=measure(features(rgb[select]),src,goal or {"L50":[src["L50"],1]},True)
            guards.extend(name+"."+g for g in stats["guards"])
            if goal:
                losses.append(stats["loss"])
        loss=float(np.mean(losses))
        cost=loss+.002*sum(((p[k]-initial[k])/radius)**2 for k in axes)
        trial=dict(index=len(trials),params=p,loss=loss,cost=cost,guards=guards)
        seen[key]=trial
        trials.append(trial)
        return trial
    def rank(t):
        return (bool(t["guards"]),len(t["guards"]),t["cost"],t["index"])
    best=score(initial)
    for step in (radius,max(1,radius//2),max(1,radius//4)):
        for k in axes:
            center=best["params"]
            for sign in (-1,1):
                v=max(0,initial[k]-radius,min(100,initial[k]+radius,center[k]+sign*step))
                candidate=score(dict(center,**{k:v}))
                if rank(candidate)<rank(best):
                    best=candidate
    check(not best["guards"],"本轮没有通过肤色保护检查的候选，请降低当前强度或扩大搜索范围")
    return targets,trials,best


def run(folder,src,path,initial,mask,excluded,style_id,radius):
    start=time.perf_counter()
    check(isinstance(style_id,str) and style_id in STYLES and STYLES[style_id].is_file(),"参考风格不可用")
    check(type(radius) is int and 1<=radius<=40,"搜索半径须为 1–40 的整数")
    style=style_for(SimpleNamespace(style=STYLES[style_id]))
    source=metadata(src)[0]
    rec,maps=m14.frozen(path,source,m14.VERSION)
    maps=m14.protect_maps(maps,excluded)
    detail=m14.restore(path,rec,rec["crop"]) if rec["layers"] else None
    image=load(src,False)
    _,_,terms,masks=prepare(image,maps,rec,initial,detail)
    del image,detail
    targets,trials,best=optimize(terms,masks,initial,style["pooled"],radius)
    result=dict(run=folder.name,style=style_id,references=len(style["works"]),radius=radius,
                params=best["params"],initial=initial,mask=mask,selected=best["index"],
                evaluations=len(trials),before=trials[0]["loss"],after=best["loss"],
                initial_guards=trials[0]["guards"],seconds=round(time.perf_counter()-start,3))
    report=dict(result,engine=VERSION,command="search",source=source,recipe_digest=digest(rec),
                style_digest=digest(style),session_id=uuid.uuid4().hex,revision=1,
                status="pending_review",targets=targets)
    folder.mkdir(parents=True)
    write_json(folder/"report.json",report)
    write_json(folder/"trials.json",trials)
    write_json(folder/"profile.json",profile(best["params"]))
    write_json(folder/"style.json",style)
    notebook(folder,report,[
        ("brief","ok","单图局部参数搜索，未记录用户偏好。",["report.json"]),
        ("masks","ok","冻结选区和保护层编号见报告。",["report.json"]),
        ("tone","ok","参考作品肤色统计与有界搜索。",["style.json","trials.json"]),
        ("skin","ok","沿用原片纹理与光泽细节。",["profile.json"]),
        ("balance","ok","检查采样肤色漂移与剪切。",["trials.json"]),
        ("review","pending_review","统计误差仅用于排序。请在单图界面复核。",["report.json"]),
        ("finish","pending_review","原尺寸导出时再次检查。",["profile.json"])])
    return result
