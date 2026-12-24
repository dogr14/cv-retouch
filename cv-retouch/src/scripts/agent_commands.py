"""Strict, offline instructions for one bound layer. No model code is executed."""
import re
from decimal import Decimal
from local_grade import RANGES, validate
from retouch_core import check

NAMES={"曝光":"exposure","亮度":"exposure","提亮":"exposure","冷暖":"warmth","色温":"warmth",
       "饱和度":"saturation","磨皮":"smooth","明暗塑形":"sculpt","塑形":"sculpt","立体感":"sculpt"}
HINTS={
    "提亮":("exposure",5),"亮":("exposure",5),"压暗":("exposure",-5),"暗":("exposure",-5),
    "冷":("warmth",-2),"偏冷":("warmth",-2),"暖":("warmth",2),"偏暖":("warmth",2),
    "鲜艳":("saturation",4),"淡":("saturation",-4),"磨皮":("smooth",10),
    "增加立体感":("sculpt",5),"增强立体感":("sculpt",5),"柔化光影":("sculpt",-5)}
CONTROLS="|".join(NAMES)


def text_plan(text,history):
    check(isinstance(text,str) and 0<len(text.strip())<=180,"请输入简短的局部指令")
    changes=[]
    locks=[]
    text=re.sub(r"^亮度加得太多了?[，,](?=(?:把)?(?:刚才的)?(?:提亮|曝光|亮度)减半)","",text.strip())
    for clause in re.split(r"[，,。；;、]|然后|并且",re.sub(r"\s+","",text.strip())):
        if not clause:
            continue
        s=re.sub(r"^(?:只|请|帮我|把|让|给|这个区域|这块皮肤|这块|这里|选区|局部|稍微|再|稍|刚才的)+","",clause)
        if s in ("别磨皮","不要磨皮","不磨皮","保留皮肤纹理","保留纹理"):
            locks.append("smooth")
            continue
        if s in ("其他不变","其他保持不变","其它保持不变"):
            continue
        m=re.fullmatch("("+CONTROLS+")?(减半|降低一半|恢复原样|恢复原值)",s)
        if m:
            k=NAMES.get(m[1])
            if not k:
                check(len(history)>1,"没有可减半的上一步")
                last=[a for a in RANGES if history[-1][a]!=history[-2][a]]
                check(len(last)==1,"请指明要调整哪一项，例如「提亮减半」")
                k=last[0]
            op,v=("set",history[0][k]) if m[2].startswith("恢复") else ("scale_last",50)
        elif (m:=re.fullmatch("("+CONTROLS+r")(加|减|增加|减少|提高|降低)(一点点|一点|一些|些)",s)):
            k=NAMES[m[1]]
            op="add"
            v={"exposure":5,"warmth":2,"saturation":4,"smooth":10,"sculpt":5}[k]
            if m[2] in ("减","减少","降低"):
                v=-v
        elif (hint:=re.sub(r"(一点点|一点|一些|些)$","",s)) in HINTS:
            k,v=HINTS[hint]
            op="add"
        elif (m:=re.fullmatch(r"(提亮|压暗)(\d+(?:\.\d+)?)(?:ev|档)",s,re.I)):
            ev=Decimal(m[2])*100
            check(ev==int(ev) and ev<=100,"曝光变化请用 0.01 EV 的整数倍，最多 1 EV")
            k,op,v="exposure","add",int(ev)*(1 if m[1]=="提亮" else -1)
        elif (m:=re.fullmatch("("+CONTROLS+r")(调到|设为|改为|加|减|增加|减少|提高|降低|\+|-)([+-]?\d{1,3})(?:格)?",s)):
            k=NAMES[m[1]]
            op="set" if m[2] in ("调到","设为","改为") else "add"
            check(op=="set" or m[3].isdigit(),"请只指定一个调整方向")
            v=int(m[3])*(-1 if m[2] in ("减","减少","降低","-") else 1)
        else:
            raise ValueError("未识别「"+clause+"」，本次未调整。可试「提亮一点，冷一点」或「饱和度减5」")
        changes.append(dict(control=k,op=op,value=v))
    return dict(status="preview",changes=changes,locks=locks)


def next_values(data,history):
    check(("plan" in data)!=("text" in data),"请选择一种指令格式")
    p=text_plan(data["text"],history) if "text" in data else data["plan"]
    check(isinstance(p,dict) and set(p)<={"status","changes","locks","message"} and p.get("status")=="preview",
          "只接受预览方案")
    changes=p.get("changes")
    locks=p.get("locks",[])
    check(isinstance(locks,list) and all(isinstance(k,str) and k in RANGES for k in locks),"不支持的锁定项")
    check(isinstance(changes,list) and 1<=len(changes)<=5,"一次调整 1–5 项")
    result=history[-1].copy()
    used=set(locks)
    for c in changes:
        check(isinstance(c,dict) and set(c)=={"control","op","value"},"无效局部操作")
        k,op,v=c["control"],c["op"],c["value"]
        check(isinstance(k,str) and k in RANGES and k not in used,"参数未知、重复或与锁定项冲突")
        used.add(k)
        check(type(v) is int and op in ("set","add","scale_last"),"需要整数和有效操作")
        if op=="add":
            v+=result[k]
        elif op=="scale_last":
            check(0<=v<=100,"比例范围为 0–100")
            prior=next((h[k] for h in reversed(history[:-1]) if h[k]!=result[k]),None)
            check(prior is not None,"该参数尚无修改记录")
            v=prior+round((result[k]-prior)*v/100)
        result[k]=v
    validate(result)
    check(result!=history[-1],"参数没有变化")
    return result
