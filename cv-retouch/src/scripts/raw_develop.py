"""LibRaw linear decode and versioned, tiled display rendering."""
import hashlib
import json
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

import rawpy
import working_color as work
from project_paths import CACHE
from retouch_core import np,cv2,check

EXT=set(".raw .dng .cr2 .cr3 .crw .nef .nrw .arw .sr2 .srf .raf .orf .rw2 .pef .srw .3fr .erf .kdc .mrw .x3f .iiq .rwl .mos .dcr .mef".split())
ENGINE="libraw-"+".".join(map(str,rawpy.libraw_version))+"/rawpy-"+rawpy.__version__
RANGES=dict(temp=[-100,100],tint=[-100,100],exposure=[-5,5],highlights=[0,100],
            shadows=[-100,100],contrast=[-100,100],saturation=[-100,100])
EXTRA={"blacks":0,"whites":0,"vibrance":0}
RANGES.update({k:[-100,100] for k in EXTRA})
LOCK=threading.RLock()
ROOT=CACHE/"developed"


def variant_identity(sha,version):
    """First import retains its historical ID. Only a new development has a scoped ID."""
    if version is None:
        return sha
    check(type(version)==str and re.fullmatch("[0-9a-f]{64}",version),"显影版本摘要无效")
    return hashlib.sha256(("develop/"+sha+"/"+version).encode("ascii")).hexdigest()


def defaults(sha,version=2):
    return dict(version=version,engine=ENGINE,source_sha256=sha,
                decode=dict(demosaic="AHD",highlight="blend",orientation="auto"),
                wb=dict(mode="as_shot",temp=0,tint=0),
                tone=dict(exposure=0,highlights=0,shadows=0,contrast=0,saturation=0,**(EXTRA if version==2 else {})),
                profile="standard")


def canonical(d):
    return json.dumps(d,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def digest(d):
    return hashlib.sha256(canonical(d)).hexdigest()


def validate(d,sha):
    check(type(d)==dict and type(d.get("version"))==int and d["version"] in (1,2),"显影版本无效")
    base=defaults(sha,d["version"])
    check(d.keys()==base.keys() and
          all(d[k]==base[k] for k in ("version","engine","source_sha256","decode")),
          "显影版本、解码器、原片摘要或字段不匹配")
    for k in ("wb","tone"):
        check(type(d[k])==dict and d[k].keys()==base[k].keys(),"显影字段不完整")
    check(d["profile"] in ("standard","linear") and d["wb"]["mode"] in ("as_shot","daylight","custom"),
          "显影风格或白平衡无效")
    for k,(lo,hi) in RANGES.items():
        if k in EXTRA and d["version"]==1:
            continue
        value=d["wb" if k in ("temp","tint") else "tone"][k]
        check(type(value) in (int,float) and lo<=value<=hi,"显影参数越界 "+k)
    return d


def recipe(path,sha):
    side=path.with_name("develop.json")
    if not side.exists():
        return defaults(sha,1)
    check(side.stat().st_size<=8192 and side.resolve()==side.absolute(),"显影边车异常")
    return validate(json.loads(side.read_bytes()),sha)


@contextmanager
def opened(path):
    try:
        with rawpy.RawPy() as raw:
            raw.open_file(str(path))
            s=raw.sizes
            check(2<=min(s.width,s.height) and max(s.raw_width*s.raw_height,s.width*s.height)<=60000000,
                  "RAW 尺寸超过限制")
            yield raw
    except rawpy.LibRawError as e:
        raise ValueError("LibRaw 无法解析该相机 RAW 或文件已损坏") from e


def probe(path):
    with opened(path) as raw:
        s=raw.sizes
        w,h=(s.height,s.width) if s.flip&4 else (s.width,s.height)
        other=raw.other
        return dict(format="RAW",width=w,height=h,orientation={0:1,3:3,5:8,6:6}.get(s.flip,1),
                    mode="RGB",color="LibRaw to sRGB",bit_depth=int(raw.white_level).bit_length(),
                    alpha=False,dpi=None,icc_sha256=None,engine=ENGINE,
                    camera={k:str(getattr(other,k,"")) for k in ("iso_speed","shutter_speed","aperture","focal_length")},
                    lens=str(getattr(raw.lens,"model","")),warnings=[])


RAW_SPACES={"sRGB":rawpy.ColorSpace.sRGB,"Display P3":rawpy.ColorSpace.P3D65,
            "Adobe RGB (1998)":rawpy.ColorSpace.Adobe,"Rec. 2020":rawpy.ColorSpace.Rec2020}


def decode(path,d,small=False,*,working_profile="sRGB"):
    with opened(path) as raw:
        raw.unpack()
        wb=d["wb"]["mode"]
        high=d["tone"]["highlights"]
        mode=rawpy.HighlightMode
        a=raw.postprocess(half_size=small,use_camera_wb=wb!="daylight",no_auto_bright=True,
                          gamma=(1,1),output_bps=16,output_color=RAW_SPACES[working_profile],
                          demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
                          highlight_mode=mode.Clip if not high else mode.Blend if high<70 else mode.ReconstructDefault)
    if small and max(a.shape[:2])>1600:
        scale=1600/max(a.shape[:2])
        a=cv2.resize(a,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    return a


def render(a,d,*,working_profile="sRGB"):
    weights=np.array(work.WEIGHTS[working_profile],np.float32)
    wb,t=d["wb"],d["tone"]
    gain=np.full(3,2**t["exposure"],np.float32)
    if wb["mode"]=="custom":
        gain*=np.exp2([wb["temp"]/180,-wb["tint"]/180,-wb["temp"]/180])
    out=np.empty_like(a)
    for start in range(0,len(a),128):
        x=a[start:start+128].astype(np.float32)*(gain/65535)
        x*=1+(t["shadows"]/100)*(1-np.minimum(x,1))**3
        x/=1+x*(t["highlights"]/300)
        if d["profile"]=="standard":
            x=x*1.15/(1+.15*x)
        y=x@weights
        x+=(x-y[...,None])*(t["saturation"]/100)
        if t.get("vibrance"):
            # Reduce the effect on already saturated colors and keep neutrals neutral.
            chroma=np.ptp(x,axis=2)/np.maximum(.001,np.max(x,axis=2))
            x+=(x-y[...,None])*((1-np.clip(chroma,0,1))*t["vibrance"]/100)[...,None]
        np.clip(x,0,1,out=x)
        x=work.encode(x,working_profile)
        x+=t["contrast"]/100*x*(1-x)*(2*x-1)
        if t.get("blacks") or t.get("whites"):
            x+=(t["blacks"]*(1-x)**4+t["whites"]*x**4)*.001
        out[start:start+128]=np.rint(np.clip(x,0,1)*65535)
    return out


def tiff(a):
    ok,encoded=cv2.imencode(".tif",a[:,:,::-1],[cv2.IMWRITE_TIFF_COMPRESSION,1])
    check(ok,"16 位 TIFF 编码失败")
    return encoded


def frame(path,d,fresh=False,*,working_profile="sRGB"):
    if working_profile!="sRGB":
        # The historical cache contains only sRGB. Never key wide renders by the sidecar alone.
        with LOCK:
            return render(decode(path,d,working_profile=working_profile),d,working_profile=working_profile)
    target=ROOT/d["source_sha256"]/(digest(d)+".tif")
    with LOCK:
        if not fresh and target.is_file():
            check(target.resolve()==target.absolute(),"显影缓存不能使用链接")
            a=cv2.imread(str(target),cv2.IMREAD_UNCHANGED)
            if a is not None and a.dtype==np.uint16 and a.ndim==3 and a.shape[2]==3:
                return cv2.cvtColor(a,cv2.COLOR_BGR2RGB)
        a=render(decode(path,d),d)
        target.parent.mkdir(parents=True,exist_ok=True)
        check(target.parent.resolve()==target.parent.absolute(),"显影缓存目录不能使用链接")
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                p=Path(tmp)/target.name
                tiff(a).tofile(p)
                try:
                    os.link(p,target)
                except FileExistsError:
                    pass
        return a

