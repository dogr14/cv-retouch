"""One canonical render, strict delivery options, then reopen before publication."""
import hashlib
import json
import re
import struct
from pathlib import Path
import PIL
from PIL import Image,ImageCms,ImageColor,PngImagePlugin,TiffImagePlugin
import source_io as source
import psd_flat
import precision_io as precision
import working_color as work
from project_paths import CONFIG
from retouch_core import check,np

SUB=["4:4:4","4:2:2","4:2:0"]
DEPTHS={"jpeg":[8],"png":[8,16],"tiff":[8,16],"psd":[8,16],"psb":[8,16],"webp":[8],"avif":[8,10]}
OPTIONS={
    "jpeg":dict(quality=(1,100),subsampling=SUB,progressive=bool,optimize=bool),
    "png":dict(compress_level=(0,9)),
    "tiff":dict(compression=["none","lzw","deflate"]),
    "psd":dict(layered=bool),
    "psb":dict(layered=bool),
    "webp":dict(quality=(1,100),method=(0,6),lossless=bool),
    "avif":dict(quality=(1,100),speed=(0,10),subsampling=SUB,lossless=bool)}
EXT={k:("."+k,) if k in ("psd","psb") else source.FORMATS[k.upper()] for k in OPTIONS}
PRESETS=json.loads((CONFIG/"export_presets.json").read_bytes())
STANDARD=("retouched.png",precision.MASTER,"profile.json","recipe.json","retouch.ipynb","export.json")
INTENTS=["perceptual","relative","saturation","absolute"]
MIME={".tif":"image/tiff",".tiff":"image/tiff",".webp":"image/webp",".avif":"image/avif",
      ".psd":"image/vnd.adobe.photoshop",".psb":"image/vnd.adobe.photoshop",".jpeg":"image/jpeg"}


def profiles():
    out={}
    for p in (CONFIG/"icc").glob("*.icc"):
        if p.resolve()==p.absolute() and p.is_file() and p.stat().st_size<=4194304:
            try:
                if source.profile(p.read_bytes()).profile.xcolor_space.strip()=="RGB":
                    out[p.name]=p
            except ValueError:
                continue
    return out


def registry():
    return dict(imports=sorted(source.EXT),raw=sorted(source.raw.EXT),limits=dict(bytes=source.LIMIT,pixels=source.PIXELS),
                working_profiles=list(work.WEIGHTS),intents=INTENTS,
                ranges=source.raw.RANGES,presets=PRESETS,profiles=["sRGB","original",*precision.BUILTINS,*profiles()],
                formats={k:dict(ext=EXT[k],depths=DEPTHS[k],iptc=k=="tiff",dpi=k in ("jpeg","png","psd","psb","tiff"),
                         options={n:"bool" if v==bool else v for n,v in opts.items()}) for k,opts in OPTIONS.items()})


def filename(name,fmt):
    return (type(name)==str and re.fullmatch(r"[\w-][\w -]{0,95}\.[a-zA-Z]{3,4}",name)
            and not Path(name).stem.endswith(" ") and not Path(name).is_reserved() and name.lower() not in STANDARD
            and Path(name).suffix.lower() in EXT[fmt])


def files(folder):
    names=[n for n in STANDARD if (folder/n).is_file()]
    manifest=folder/"export.json"
    if "export.json" in names and manifest.resolve()==manifest.absolute():
        s=json.loads(manifest.read_bytes())["spec"]
        if filename(s["filename"],s["format"]) and (folder/s["filename"]).is_file():
            names.insert(0,s["filename"])
    return names


def fields(obj,allowed):
    check(type(obj)==dict and obj.keys()<=set(allowed),"导出规格字段不正确")


def validate(spec):
    fields(spec,"version format filename color bit_depth resize options metadata matte".split())
    fmt=spec.get("format")
    check(type(fmt)==str and fmt in OPTIONS and type(spec.get("version"))==int and spec["version"]==1
          and type(spec.get("bit_depth",8))==int and spec.get("bit_depth",8) in DEPTHS[fmt],"格式与导出位深不匹配或版本错误")
    name=spec.get("filename","export"+EXT[fmt][0])
    check(filename(name,fmt),"文件名无效、保留或扩展名不匹配")
    opts=spec.get("options",{})
    fields(opts,OPTIONS[fmt])
    for key,value in opts.items():
        rule=OPTIONS[fmt][key]
        ok=(type(value)==bool if rule==bool else value in rule if type(rule)==list
            else type(value)==int and rule[0]<=value<=rule[1])
        check(ok,"编码参数无效 "+key)
    if fmt=="avif" and opts.get("lossless"):
        check(opts.get("subsampling","4:4:4")=="4:4:4" and opts.get("quality",100)==100,
              "无损 AVIF 需要质量 100 和 4:4:4")
    color=spec.get("color",{})
    fields(color,("profile","intent","bpc","working_profile"))
    if "working_profile" in color:
        work.validate(color["working_profile"])
        check(spec.get("bit_depth",8)>8,"工作色域仅支持 10/16 位成片")
    color=dict({"profile":"sRGB","intent":"relative","bpc":True},**color)
    check(color["profile"] in ("sRGB","original",*precision.BUILTINS,*profiles()) and color["intent"] in INTENTS
          and type(color["bpc"])==bool,"ICC 配置或意图不支持")
    r=spec.get("resize",{"mode":"none"})
    modes={"none":[],"long_edge":["long_edge"],"percent":["percent"],"width_height":["width","height"]}
    check(type(r)==dict and r.get("mode") in modes,"缩放模式错误")
    keys=modes[r["mode"]]
    fields(r,["mode","filter","upscale",*keys])
    check(type(r.get("upscale",False))==bool and r.get("filter","lanczos") in ("lanczos","bicubic")
          and all(type(r.get(k))==int and 1<=r[k]<=(1000 if k=="percent" else 60000) for k in keys),"缩放参数错误")
    meta=spec.get("metadata",{})
    fields(meta,("exif","gps","xmp","iptc","dpi"))
    meta=dict({"exif":"camera","gps":False,"xmp":False,"iptc":False},**meta)
    check(meta["exif"] in ("none","camera","all") and all(type(meta[k])==bool for k in ("gps","xmp","iptc"))
          and type(meta.get("dpi",72))==int and 1<=meta.get("dpi",72)<=9600
          and (not meta["iptc"] or fmt=="tiff") and (not meta["gps"] or meta["exif"]=="all"),"元数据策略不支持")
    matte=spec.get("matte","#ffffff")
    check(type(matte)==str and re.fullmatch("#[0-9a-fA-F]{6}",matte),"垫底色应为 #RRGGBB")
    return dict(version=1,format=fmt,filename=name,color=color,bit_depth=spec.get("bit_depth",8),options=opts,
                resize=r,metadata=meta,matte=matte)


def output_size(dimensions,r):
    mode=r["mode"]
    if mode=="none":
        return dimensions
    if mode=="percent":
        factor=r["percent"]/100
    elif mode=="long_edge":
        factor=r["long_edge"]/max(dimensions)
    else:
        factor=min(r["width"]/dimensions[0],r["height"]/dimensions[1])
    if not r.get("upscale"):
        factor=min(1,factor)
    size=tuple(max(2,round(n*factor)) for n in dimensions)
    check(size[0]*size[1]<=source.PIXELS,"导出超过 6000 万像素")
    return size


def resize(im,r):
    size=output_size(im.size,r)
    return im.resize(size,Image.Resampling[r.get("filter","lanczos").upper()]) if size!=im.size else im


def exif_data(ex,meta,warnings,software="CV Retouch M4.3"):
    if meta["exif"]=="none":
        return b""
    dst=Image.Exif()
    sub={}
    for group,target in ((ex,dst),(ex.get_ifd(34665),sub)):
        for tag,value in group.items():
            # Never copy source strip/tile pointers, maker previews, thumbnails or old dimensions.
            if tag in source.CAMERA or (meta["exif"]=="all" and tag in
                    (270,315,33432,37510,37520,37521,37522,42032,42033,42037,41986,41988,41990)):
                target[tag]=value
    if meta["exif"]=="all":
        warnings.append("仅复制可安全重写的 EXIF，排除缩略图、私有块和原图布局")
    if sub:
        dst[34665]=sub
    if meta["gps"] and 34853 in ex:
        dst[34853]=ex.get_ifd(34853)
    dst[274]=1
    dst[305]=software
    return dst.tobytes()


def attach_ifds(path,children,extra=None):
    """libtiff cannot encode nested EXIF in Pillow. Append a new directory in the staged TIFF.
    Preserve existing raw entries verbatim, including absolute strip and ICC offsets.
    """
    with path.open("r+b") as f:
        prefix=f.read(2)
        order="<" if prefix==b"II" else ">"
        check(struct.unpack(order+"H",f.read(2))[0]==42,"仅支持经典 TIFF")
        f.seek(struct.unpack(order+"I",f.read(4))[0])
        count=struct.unpack(order+"H",f.read(2))[0]
        entries=[f.read(12) for _ in range(count)]
        check(f.read(4)==bytes(4),"不能修改多页 TIFF")
        f.seek(0,2)
        for tag,values in children.items():
            if f.tell()%2:
                f.write(bytes(1))
            child=TiffImagePlugin.ImageFileDirectory_v2(prefix=prefix,group=tag)
            child.update(values)
            entries.append(struct.pack(order+"HHII",tag,4,1,f.tell()))
            f.write(child.tobytes(f.tell()))
        if extra:
            # Encode variable-length values with their final absolute offsets.
            tags=TiffImagePlugin.ImageFileDirectory_v2(prefix=prefix)
            tags.update(extra)
            start=f.tell()
            block=tags.tobytes(start)
            n=struct.unpack(order+"H",block[:2])[0]
            entries.extend(block[i:i+12] for i in range(2,2+12*n,12))
            f.write(block)
        start=f.tell()
        f.write(struct.pack(order+"H",len(entries)))
        f.write(b"".join(sorted(entries,key=lambda b:struct.unpack(order+"H",b[:2])[0])))
        f.write(bytes(4))
        f.seek(4)
        f.write(struct.pack(order+"I",start))


def encode(path,im,s,icc,info,ex,warnings,original=None):
    fmt,m=s["format"],s["metadata"]
    opts=s["options"].copy()
    dpi=m.get("dpi") or round((info.get("dpi") or (72,))[0]) or 72
    check(1<=dpi<=65535,"原片 DPI 不支持，请手动指定")
    native=isinstance(im,np.ndarray)
    software=precision.SOFTWARE if native else "CV Retouch M4.3"
    exif=exif_data(ex,m,warnings,software)
    xmp=info.get("xmp") or info.get("XML:com.adobe.xmp") if m["xmp"] else None
    if isinstance(xmp,str):
        xmp=xmp.encode()
    if m["xmp"] or m["iptc"]:
        warnings.append("原始 XMP/IPTC 可能包含位置或身份信息")
    if m["xmp"] and not xmp:
        warnings.append("原片没有可读取的 XMP")
    if native:
        iptc=info.get("iptc") if m["iptc"] else None
        if m["iptc"] and not iptc:
            warnings.append("原片没有可读取的 IPTC")
        if fmt=="png":
            precision.png(path,im,icc,opts.get("compress_level",6),dpi,exif,xmp)
        elif fmt in ("psd","psb"):
            psd_flat.write(path,im,icc,dpi,exif,xmp,original)
        elif fmt=="tiff":
            precision.tiff(path,im,icc,opts.get("compression","lzw"),dpi,xmp,iptc,software if exif else False)
            if exif:
                tags=Image.Exif()
                tags.load(exif)
                children={k:tags.get_ifd(k) for k in (34665,34853) if k in tags}
                extra={k:v for k,v in tags.items() if k not in (274,305,34665,34853)}
                if children or extra:
                    attach_ifds(path,children,extra)
        else:
            if exif or xmp or "dpi" in m:
                warnings.append("10 位或无损 AVIF 仅嵌入 ICC，不写 EXIF、XMP 和 DPI")
            precision.avif(path,im,s["bit_depth"],opts,icc)
        precision.verify(path,im,s,icc,exif,xmp,dpi,iptc)
        return
    im.info.clear()
    if fmt in ("psd","psb"):
        psd_flat.write(path,im,icc,dpi,exif,xmp,original)
        return
    if fmt in ("jpeg","png","tiff"):
        opts["dpi"]=(dpi,dpi)
    elif "dpi" in m:
        warnings.append("该编码器不写 DPI")
    if exif:
        opts["exif"]=exif
    children={}
    if fmt=="tiff":
        opts["compression"]={"none":"raw","lzw":"tiff_lzw","deflate":"tiff_adobe_deflate"}[opts.get("compression","lzw")]
        tags=Image.Exif()
        if exif:
            tags.load(opts.pop("exif"))
            for tag in (34665,34853):
                if tag in tags:
                    children[tag]=tags.get_ifd(tag)
                    del tags[tag]
        if xmp:
            tags[700]=xmp
        if m["iptc"]:
            if "iptc" in info:
                tags[33723]=info["iptc"]
            else:
                warnings.append("原片没有可读取的 IPTC")
        opts["tiffinfo"]=tags
    elif xmp and fmt=="png":
        opts["pnginfo"]=PngImagePlugin.PngInfo()
        opts["pnginfo"].add_itxt("XML:com.adobe.xmp",xmp.decode())
    elif xmp:
        opts["xmp"]=xmp
    if fmt=="avif" and im.mode=="RGBA" and not opts.get("lossless"):
        warnings.append("AVIF 有损编码可能改变透明度，精确保留请用 PNG")
    if fmt=="webp":
        opts["exact"]=True
    with path.open("xb") as f:
        im.save(f,format=fmt.upper(),icc_profile=icc,**opts)
    if children:
        attach_ifds(path,children)
    saved,_=source.extras(path)
    if xmp:
        check(saved.get("xmp")==xmp,"XMP 回读不一致")
    if fmt=="tiff" and m["iptc"] and "iptc" in info:
        check(saved.get("iptc")==info["iptc"],"IPTC 回读不一致")
    if fmt in ("jpeg","png","tiff"):
        check(abs(saved["dpi"][0]-dpi)<1,"DPI 回读不一致")


def verify(path,im,s,icc):
    meta=source.probe(path,limit=2*1024**3)
    info,ex=source.extras(path)
    check((meta["width"],meta["height"])==im.size and meta["bit_depth"]==8 and
          info.get("icc_profile")==icc and meta["orientation"]==1,"导出尺寸、位深、方向或 ICC 校验失败")
    if s["format"] in ("psd","psb"):
        a=psd_flat.read(path,True)
    else:
        with Image.open(path) as result:
            a=np.array(result)
    expected=np.asarray(im)
    if im.mode=="RGBA" and a.shape[2]==3 and np.all(expected[:,:,3]==255):
        expected=expected[:,:,:3]
    check(a.shape==expected.shape,"导出通道校验失败")
    if a.shape[2]==4:
        delta=np.abs(a[:,:,3].astype(np.int16)-expected[:,:,3])
        check(not delta.any() or (s["format"]=="avif" and delta.mean()<10),"透明度校验失败")
    if s["format"] in ("psd","psb","tiff","png") or s["options"].get("lossless"):
        check(np.array_equal(a,expected),"编码器未能无损还原像素，请更换格式或关闭无损")
    if s["metadata"]["exif"]!="none":
        check(ex.get(305)=="CV Retouch M4.3","EXIF 写入失败")


GAMUT_THRESHOLD=257


def gamut_grid(frame):
    """One master grid for both the export manifest and the proof overlays."""
    h,w=frame.shape[:2]
    dy,dx=(h+511)//512,(w+511)//512
    grid=frame[dy//2::dy,dx//2::dx]
    visible=grid[:,:,3]>0 if grid.shape[2]==4 else np.ones(grid.shape[:2],bool)
    rgb=np.ascontiguousarray(grid[visible,:3].reshape(-1,1,3))
    if rgb.dtype==np.uint8:
        rgb=rgb.astype(np.uint16)*257
    return rgb,visible


def gamut_mask(samples,working_icc,output_icc,intent=1,bpc=True):
    rgb,visible=samples
    mask=np.zeros_like(visible)
    if len(rgb) and not work.same_profile(working_icc,output_icc):
        delivered=source.convert16(rgb,working_icc,output_icc,intent=intent,bpc=bpc)
        try:
            recovered=source.convert16(delivered,output_icc,working_icc,intent=intent,bpc=bpc)
        except precision.imagecodecs.CmsError:
            # Some custom output profiles can only be used in the forward direction.
            return None
        error=np.max(np.abs(recovered.astype(np.int32)-rgb),axis=2)
        mask[visible]=error.ravel()>GAMUT_THRESHOLD
    return mask


def gamut_check(frame,working_icc,output_icc,intent,bpc):
    """Estimate round-trip loss on at most 512 x 512 visible master samples."""
    samples=gamut_grid(frame)
    preview=gamut_mask(samples,working_icc,work.profile("sRGB"))
    delivery=gamut_mask(samples,working_icc,output_icc,intent,bpc)
    return dict(samples=len(samples[0]),threshold=GAMUT_THRESHOLD,srgb_changed=int(preview.sum()),
                output_changed=None if delivery is None else int(delivery.sum()))


def publish(folder,src,spec):
    s=validate(spec)
    info,ex=source.extras(src)
    warnings=[]
    if s["metadata"]["exif"]!="none" and src.suffix.lower() in source.raw.EXT and not source.camera(ex):
        warnings.append("此 RAW 缺少可迁移的拍摄 EXIF")
    high=s["bit_depth"]>8
    color=s["color"]
    working="sRGB"
    if high:
        im,working_icc=precision.read_master(folder,with_icc=True)
        working=work.identify(working_icc)
        check(color.get("working_profile",working)==working,"导出规格与母版工作色域不一致，请从原片重新渲染")
        color["working_profile"]=working
        meta=source.probe(src)
        if meta["bit_depth"]==8 and meta["format"]!="RAW":
            warnings.append("原片为 8 位，16 位运算保留新产生的中间色阶，无法恢复原片已丢失的细节")
    else:
        with Image.open(folder/"retouched.png") as canonical:
            im=canonical.copy()
    key=color["profile"]
    icc=source.SRGB.tobytes()
    if key!="sRGB":
        if key in precision.BUILTINS:
            icc=precision.profile(key)
        else:
            icc=info.get("icc_profile") if key=="original" else profiles()[key].read_bytes()
        check(icc and source.profile(icc).profile.xcolor_space.strip()=="RGB","缺少有效的 RGB ICC")
    intent=INTENTS.index(color["intent"])
    if high:
        gamut=gamut_check(im,working_icc,icc,intent,color["bpc"])
        if gamut["output_changed"] is None:
            warnings.append("输出 ICC 缺少反向转换，无法估计颜色变化")
        elif gamut["output_changed"]:
            fraction=gamut["output_changed"]/gamut["samples"]
            warnings.append(f"成片 ICC 往返转换后，{fraction:.2%} 的抽样像素有通道偏差超过 1 个 8 位色阶")
        im=source.convert16(im,working_icc,icc,intent=intent,bpc=color["bpc"])
    elif key!="sRGB":
        im=ImageCms.profileToProfile(im,source.SRGB,source.profile(icc),outputMode=im.mode,
             renderingIntent=intent,flags=ImageCms.Flags.BLACKPOINTCOMPENSATION if color["bpc"] else 0)
    if high:
        r=s["resize"]
        im=precision.resize(im,output_size(im.shape[1::-1],r),r.get("filter","lanczos"))
    else:
        im=resize(im,s["resize"])
    if s["format"]=="jpeg" and im.mode=="RGBA":
        bg=Image.new("RGB",im.size,ImageColor.getrgb(s["matte"]))
        bg.paste(im,mask=im.getchannel("A"))
        im=bg
        warnings.append("JPEG 透明区域已按 "+s["matte"]+" 垫底")
    path=folder/s["filename"]
    if s["format"]=="avif" and s["options"].get("lossless") and not high:
        im=np.asarray(im)
    original=None
    if s["options"].get("layered"):
        warnings.append("分层文件含未精修的 Original 隐藏图层，交付前请确认")
        # A pre-M4.6 replay may have used the old input transform to build its
        # master. The hidden Original must start from that same working frame.
        report=folder/"report.json"
        legacy=high and report.is_file() and json.loads(report.read_bytes()).get("icc_transform")=="legacy"
        a=source.load(src,False,high_precision=high,working_profile=working,legacy=legacy)
        if high:
            a=source.convert16(a,working_icc,icc,intent=intent,bpc=color["bpc"])
            original=precision.resize(a,im.shape[1::-1],s["resize"].get("filter","lanczos"))
        else:
            before=Image.fromarray(a)
            if key!="sRGB":
                before=ImageCms.profileToProfile(before,source.SRGB,source.profile(icc),outputMode=before.mode,
                     renderingIntent=intent,flags=ImageCms.Flags.BLACKPOINTCOMPENSATION if color["bpc"] else 0)
            original=np.asarray(resize(before,s["resize"]))
        del a
    encode(path,im,s,icc,info,ex,warnings,original)
    if not isinstance(im,np.ndarray):
        verify(path,im,s,icc)
    hashes={}
    for name in (*STANDARD[:-1],path.name):
        if (folder/name).is_file():
            with (folder/name).open("rb") as f:
                hashes[name]=hashlib.file_digest(f,"sha256").hexdigest()
    manifest=dict(spec=s,sha256=hashes,dimensions=im.shape[1::-1] if isinstance(im,np.ndarray) else im.size,
                  bit_depth=s["bit_depth"],working_depth=16 if high else 8,working_profile=working,
                  master=precision.MASTER if high else "retouched.png",
                  icc=ImageCms.getProfileDescription(source.profile(icc)).strip(),
                  icc_sha256=hashlib.sha256(icc).hexdigest(),pillow=PIL.__version__,warnings=warnings)
    if original is not None:
        manifest["layers"]=["Original","Retouched"]
    if high:
        manifest.update(input_depth=meta["bit_depth"],source_format=meta["format"],gamut=gamut,
                        working_icc_sha256=hashlib.sha256(working_icc).hexdigest(),
                        imagecodecs=precision.imagecodecs.__version__,tifffile=precision.tifffile.__version__)
    with (folder/"export.json").open("x",encoding="utf8") as f:
        json.dump(manifest,f,ensure_ascii=False,indent=2)
    return manifest

