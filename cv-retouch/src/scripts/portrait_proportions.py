"""Conservative, camera-plane measurements for read-only proportion notebooks."""
import numpy as np

import color_agent
from beauty_warp import perp
from region_grade import LABELS
from retouch_core import check, point

VERSION="changzhao.proportions/1"
SCOPE={"whole":True}
PROTECT=["hair","accessories","background"]


def validate(options):
    check(isinstance(options,dict) and options.keys()<={"hairline"},"invalid proportion options")
    if "hairline" in options:
        point(options["hairline"],"hairline")


def rounded(value):
    return round(float(value),4)


def measure(source,grid,options):
    """Percentages describe possible trials. Ratios are observations, never scores."""
    validate(options)
    extent=np.asarray(source.native_size,float)-1
    raw=np.asarray(source.landmarks,float)
    measurements={}
    notes=[]
    trials=[]
    report=dict(version=VERSION,mode=source.mode,measurements=measurements,
                notes=notes,trials=trials,plan=None)
    if (source.mode!="detail" or raw.shape!=(68,2) or not np.isfinite(raw).all()
            or (raw<0).any() or (raw>1).any() or min(extent)<1):
        notes.append("侧脸、遮挡或定位不足，保留原图。")
        return report
    p=raw*extent
    span=float(np.linalg.norm(p[16]-p[0]))
    if span<120:
        notes.append("脸部投影太小，保留原图。")
        return report
    axis=(p[16]-p[0])/span
    down=perp(axis)
    x=(p-p[0])@axis
    y=(p-p[0])@down
    widths=np.diff(x[[0,36,39,42,45,16]])
    mean_eye=float((widths[1]+widths[3])/2)
    if (min(widths)<=0 or not .1*span<mean_eye<.32*span
            or min(widths[1],widths[3])<.74*max(widths[1],widths[3])
            or not .36*span<x[30]<.64*span or not .3*span<y[8]<1.3*span):
        notes.append("左右投影差异过大或点位顺序异常，保留原图。")
        return report

    def visible(points,*,face=False):
        u,v=np.minimum((np.asarray(points)/extent*1024).astype(int),1023).T
        ok=grid[v,u]==255
        if source.opaque is not None:
            ok &= source.opaque[v,u]
        if face:
            ok &= source.ids[v,u]==LABELS.index("face_skin")
        return bool(ok.all())

    def trial(key,value,reason):
        if len(trials)<2:
            trials.append(dict(parameter=key,value=round(float(value),2),reason=reason))

    eye_gap=widths[2]/mean_eye
    measurements["eyes"]=dict(segments_in_eye_widths=[rounded(v/mean_eye) for v in widths],
                              gap_to_eye=rounded(eye_gap),face_to_eye=rounded(span/mean_eye),
                              eye_center_distance_px=rounded(widths[2]+mean_eye))
    if not visible(p[36:48],face=True):
        notes.append("眼部定位点落在保护区、遮挡或选区外，跳过双眼调整。")
    elif .65<=eye_gap<=1.45 and abs(eye_gap-1)>.12:
        # Move both eyes a small fraction of the observed gap difference.
        amount=np.clip((1-eye_gap)*100*.15/(1+eye_gap),-1.5,1.5)
        trial("eye_spacing",amount,"两眼内眼角间距与平均眼宽相差超过 12%，试调眼距。")
    elif 5.35<span/mean_eye<6 and .88<=eye_gap<=1.12:
        trial("eye_size",min(2,(span/mean_eye-5)*2),"脸宽投影超过 5.35 个眼宽，试放大双眼。")
    elif not .65<=eye_gap<=1.45:
        notes.append("眼距投影偏离较大，先检查眼角定位。")

    brow=p[[19,20,23,24]].mean(axis=0)
    middle=float((p[33]-brow)@down)
    lower=float(y[8]-y[33])
    if .18*span<middle<.8*span and .18*span<lower<.8*span:
        thirds=dict(upper_px=None,middle_px=rounded(middle),lower_px=rounded(lower),
                    lower_to_middle=rounded(lower/middle))
        measurements["thirds"]=thirds
        if "hairline" in options:
            anchor=np.asarray(options["hairline"])*extent
            upper=(brow-anchor)@down
            check(.12*span<upper<.95*span and abs((anchor-brow)@axis)<.22*span,
                  "发际线坐标应位于眉线上方、接近额头中线")
            thirds.update(upper_px=rounded(upper),upper_to_middle=rounded(upper/middle),
                          hairline=options["hairline"])
        else:
            notes.append("缺少发际线锚点，上庭留空。")
        if 1.12<lower/middle<1.45 and .06*span<y[8]-y[57]<.4*span:
            if visible(p[[8,57]]):
                trial("chin_length",-min(1.5,(lower/middle-1)*5),"下庭投影比中庭长超过 12%，试微收下巴。")
            else:
                notes.append("下巴或下唇受保护，跳过下巴调整。")
    else:
        notes.append("眉线、鼻底或下巴定位异常，跳过三庭。")

    jaw=(x[11]-x[5])/span
    if .32<jaw<1:
        measurements["jaw"]=dict(width_to_face=rounded(jaw),chin_to_face=rounded((y[8]-y[57])/span))
        if .70<jaw<.84 and visible(p[[5,8,11]]):
            trial("jaw_width",-min(2,(jaw-.67)*20),"下颌投影超过脸宽的 70%，试轻收两侧。")

    try:
        xy,scores=source.joints()
    except (RuntimeError,ValueError,OSError):
        notes.append("GPU 姿态定位不可用，仅分析面部。")
    else:
        shoulders=xy[5:7]/source.scale*extent
        a,b=sorted(shoulders,key=lambda pt:pt[0])
        width=float(np.linalg.norm(b-a))
        if (not np.isfinite(shoulders).all() or not np.all(np.asarray(scores[5:7])>=.35)
                or (shoulders<0).any() or (shoulders>extent).any() or width<=.075*min(extent)
                or (b-a)[0]<=.75*width):
            notes.append("肩部点位不可靠，跳过头肩与颈肩分析。")
        else:
            across=(b-a)/width
            offset=(a+b)*.5-p[8]
            neck=float(offset@perp(across)/width)
            measurements["shoulders"]=dict(face_to_shoulders=rounded(span/width),
                                          chin_gap_to_shoulders=None)
            if .09<neck<.68 and abs(offset@across)<.36*width:
                measurements["shoulders"]["chin_gap_to_shoulders"]=rounded(neck)
                if (.11<neck<.20 and min(scores[5:7])>=.45 and abs(axis@across)>.94
                        and visible(np.vstack((shoulders,(a+b)*.5,p[8])))):
                    trial("neck_length",min(2,(.22-neck)*22),"下巴到肩线的投影距离较短，检查领口后试调视觉颈长。")
            else:
                notes.append("下巴偏离肩线中心或距离异常，跳过颈长建议。")
    if trials:
        steps=[]
        face={t["parameter"]:t["value"] for t in trials if t["parameter"]!="neck_length"}
        if face:
            steps.append(dict(op="beauty",protect=["clothes"],adjust=face))
        for t in trials:
            if t["parameter"]=="neck_length":
                steps.append(dict(op="beauty",protect=["face_skin"],adjust={"neck_length":t["value"]}))
        report["plan"]=dict(pipeline="portrait/1",scope=SCOPE,protect=PROTECT,steps=steps)
    else:
        notes.append("没有需要试跑的调整，保留原图。")
    return report


def inspect(desk,flow,view,options):
    validate(options)
    stamp=desk.layer_stamp(flow.key)
    source=desk.landmark_frame(flow.key)
    grid,_=color_agent.resolve_grid(desk,flow.key,dict(scope=SCOPE,protect=PROTECT),
                                    source.ids,desk.exclusion(flow.job(view)))
    report=measure(source,grid,options)
    check(stamp==desk.layer_stamp(flow.key),"照片或配方已变化，请重新分析")
    return report
