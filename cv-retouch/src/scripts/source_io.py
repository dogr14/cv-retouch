"""Validate before decoding. Only RAW adds a fourth recipe identity field."""
import hashlib
import io
import imagecodecs
import tifffile
from PIL import Image,ImageCms,ImageOps,ExifTags
import raw_develop as raw
import psd_flat
import working_color as work
from working_color import SRGB
from retouch_core import check,np,cv2

LIMIT=256*1024**2
PIXELS=60000000
FORMATS={"JPEG":(".jpg",".jpeg"),"PNG":(".png",),"TIFF":(".tif",".tiff"),
         "PSD":(".psd",".psb"),"WEBP":(".webp",),"AVIF":(".avif",)}
EXT=raw.EXT.union(*FORMATS.values())
CAMERA={271,272,306,33434,33437,34850,34855,34864,34867,36867,36868,37377,37378,
        37379,37380,37381,37383,37384,37385,37386,41987,41989,42034,42035,42036}


def sha(path):
    check(0<path.stat().st_size<=LIMIT,"单张照片上限 256 MiB")
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def profile(data):
    check(0<len(data)<=4194304,"ICC 超过 4 MiB 或为空")
    try:
        return ImageCms.ImageCmsProfile(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("ICC 配置损坏") from exc


def extras(path):
    """Return embedded metadata only. Never copy encoded EXIF directly."""
    if path.suffix.lower() in FORMATS["PSD"]:
        info=psd_flat.read(path)[3]
        ex=Image.Exif()
        if info.get("exif"):
            ex.load(info["exif"])
        return info,ex
    try:
        with Image.open(path) as im:
            ex=im.getexif()
            if 34665 in ex:
                ex.get_ifd(34665)
            if 34853 in ex:
                ex.get_ifd(34853)
            info=im.info.copy()
            if im.format=="TIFF" and 282 not in im.tag_v2:
                info.pop("dpi",None)
            if im.format=="TIFF":
                for tag,k in ((700,"xmp"),(33723,"iptc")):
                    if tag in im.tag_v2:
                        info[k]=im.tag_v2[tag]
            return info,ex
    except OSError:
        if path.suffix.lower() in raw.EXT:
            return {},Image.Exif()
        raise


def camera(ex):
    tags={**ex,**ex.get_ifd(34665)}
    return {ExifTags.TAGS.get(k,str(k)):str(v)[:160] for k,v in tags.items() if k in CAMERA}


def probe(path,*,limit=LIMIT):
    ext=path.suffix.lower()
    check(ext in EXT and 0<path.stat().st_size<=limit,"格式不支持或超过 256 MiB")
    if ext in raw.EXT:
        result=raw.probe(path)
        result["camera"].update(camera(extras(path)[1]))
        return result
    if ext in FORMATS["PSD"]:
        (w,h),bits,mode,info=psd_flat.read(path)
        fmt="PSD"
        ex=extras(path)[1]
    else:
        try:
            with Image.open(path) as im:
                fmt=im.format
                check(ext in FORMATS.get(fmt,()),"扩展名与文件内容不匹配")
                w,h=im.size
                check(min(w,h)>=2 and w*h<=PIXELS,"照片尺寸无效或超过 6000 万像素")
                check(not getattr(im,"is_animated",False) and getattr(im,"n_frames",1)==1,"不支持动画或多页文件")
                mode=im.mode
                info=im.info.copy()
                ex=im.getexif()
                if 34665 in ex:
                    ex.get_ifd(34665)
                bits=8
                if fmt=="AVIF":
                    details=imagecodecs.avif_info(path.read_bytes())
                    bits=details["bitspersample"]
                    check(details["frames"]==1 and bits in (8,10),"仅支持 8/10 位静态 AVIF")
                if fmt=="PNG":
                    with path.open("rb") as f:
                        bits=f.read(25)[24]
                    check("transparency" not in info,"请转换为显式 Alpha 通道")
                if fmt=="TIFF":
                    # Pillow exposes a display-oriented TIFF size before load.
                    w,h=im.tag_v2[256],im.tag_v2[257]
                    if 282 not in im.tag_v2:
                        info.pop("dpi",None)
                    depths=im.tag_v2.get(258,(8,))
                    check(len(set(depths))==1 and im.tag_v2.get(339,(1,))[0]==1,"不支持该 TIFF 采样格式")
                    bits=depths[0]
                check(mode in ("L","LA","RGB","RGBA","I;16","I;16B","CMYK"),"不支持的颜色模式")
        except (OSError,Image.DecompressionBombError) as e:
            raise ValueError("图片损坏、尺寸超限或缺少解码器") from e
    check(bits in (8,16) or (fmt=="AVIF" and bits==10),"仅支持 8/16 位或 10 位 AVIF 输入")
    icc=info.get("icc_profile")
    if icc is not None:
        profile(icc)
    orientation=ex.get(274,1)
    if orientation in (5,6,7,8):
        w,h=h,w
    warnings=[]
    if not icc:
        warnings.append("无 ICC，按灰度 Gamma 2.2 处理" if mode.startswith(("L","I")) else "无 ICC，按 sRGB 处理")
    if mode=="CMYK":
        check(icc,"CMYK 输入需要嵌入 ICC")
        warnings.append("CMYK 已转换至 sRGB")
    return dict(format=fmt,width=w,height=h,mode=mode,bit_depth=bits,orientation=orientation,
                alpha=mode.endswith("A"),dpi=list(map(float,info["dpi"])) if info.get("dpi") else None,
                color="ICC to sRGB" if icc else "assumed sRGB",camera=camera(ex),warnings=warnings,
                icc_sha256=hashlib.sha256(icc).hexdigest() if icc else None)


def metadata(path):
    info=probe(path)
    src=dict(sha256=sha(path),width=info["width"],height=info["height"])
    if info["format"]=="RAW":
        src["develop_sha256"]=raw.digest(raw.recipe(path,src["sha256"]))
    return src,info


def orient(a,orientation):
    if orientation in (5,6,7,8):
        a=a.swapaxes(0,1)
    if orientation in (2,3,6,7):
        a=a[:,::-1]
    if orientation in (3,4,7,8):
        a=a[::-1]
    return np.ascontiguousarray(a)


def eight(a):
    if a.dtype!=np.uint16:
        return a
    out=np.empty(a.shape,np.uint8)
    for y in range(0,len(a),256):
        out[y:y+256]=(a[y:y+256].astype(np.uint32)+128)//257
    return out


def convert16(a,src,dst,*,space="rgb",intent=1,bpc=True,legacy=False):
    """LittleCMS native samples. Straight alpha never participates in ICC conversion."""
    if space=="rgb" and work.same_profile(src,dst):
        return a
    alpha=a.ndim==3 and a.shape[2]==4 and space=="rgb"
    colors=a[:,:,:3] if alpha else a
    # Interpolated CLUTs can introduce large false errors at the gamut boundary.
    flags=int(imagecodecs.CMS.FLAGS.BLACKPOINTCOMPENSATION) if bpc else 0
    if not legacy:
        flags|=int(imagecodecs.CMS.FLAGS.NOOPTIMIZE)
    out=imagecodecs.cms_transform(np.ascontiguousarray(colors),src,dst,
        colorspace=space,outcolorspace="rgb",planar=False,outplanar=False,
        outdtype=np.uint16,intent=intent,flags=flags)
    check(out.shape==(*a.shape[:2],3) and out.dtype==np.uint16,"高精度 ICC 转换失败")
    return np.dstack((out,a[:,:,3])) if alpha else out


def srgb16(a,working_profile,legacy=False):
    if working_profile=="sRGB":
        return a
    return convert16(a,work.profile(working_profile),work.profile("sRGB"),legacy=legacy)


def srgb_samples(rgb,working_profile,legacy=False):
    """Lab-based skin guards take N x 3 samples in sRGB."""
    return srgb16(rgb[:,None,:],working_profile,legacy)[:,0,:]


def apply_srgb_change(native,before,after,working_profile,legacy=False):
    """Transfer calibrated portrait edits in place, preserving the wide-gamut residual.

    The frozen portrait model was fitted to sRGB. Only the difference between its
    two projections belongs to the edit. A round-trip of every pixel would erase
    saturated colors and introduce rounding noise in protected areas.
    """
    src,dst=work.profile("sRGB"),work.profile(working_profile)
    for top in range(0,len(native),128):
        rows=slice(top,top+128)
        a,b=before[rows,:,:3],after[rows,:,:3]
        changed=np.any(a!=b,axis=2)
        if not changed.any():
            after[rows]=native[rows]
            continue
        pair=np.stack((a[changed],b[changed]),axis=1)
        after[rows]=native[rows]
        colors=convert16(pair,src,dst,legacy=legacy)
        delta=colors[:,1].astype(np.int32)-colors[:,0]
        b[changed]=(b[changed]+delta).clip(0,65535)


def preview(a,working_profile,legacy=False):
    """Prepare a real sRGB proxy without a second full-size 16-bit frame."""
    if working_profile=="sRGB":
        return eight(a)
    out=np.empty(a.shape,np.uint8)
    for y in range(0,len(a),512):
        out[y:y+512]=eight(srgb16(a[y:y+512],working_profile,legacy))
    return out


def tiff_samples(path):
    """Read native samples without libtiff flattening unassociated alpha."""
    with tifffile.TiffFile(path) as tf:
        page=tf.pages[0]
        check(page.imagewidth*page.imagelength<=PIXELS and page.samplesperpixel<=4 and
              page.bitspersample==16 and page.photometric in (0,1,2),"不支持的 16 位 TIFF 通道")
        a=page.asarray(maxworkers=1)
        if page.planarconfig==2 and a.ndim==3:
            a=np.moveaxis(a,0,-1)
        check(a.dtype==np.uint16 and a.shape[:2]==(page.imagelength,page.imagewidth),"TIFF 尺寸或位深异常")
        if a.ndim==3 and a.shape[2] in (2,4) and page.extrasamples and page.extrasamples[0]==1:
            for y in range(0,len(a),256):
                tile=a[y:y+256]
                alpha=tile[:,:,-1:].astype(np.float32)
                color=tile[:,:,:-1].astype(np.float32)
                np.divide(color*65535,alpha,out=color,where=alpha>0)
                tile[:,:,:-1]=np.rint(color).clip(0,65535)
        if page.photometric==0:
            if a.ndim==2:
                a=~a
            else:
                a[:,:,0]=~a[:,:,0]
        return a


def native_samples(path,meta):
    """Unconverted 16-bit samples in the file's own space, after orientation."""
    fmt=meta["format"]
    if fmt=="TIFF":
        a=tiff_samples(path)
    elif fmt=="PNG":
        a=imagecodecs.png_decode(path.read_bytes())
    elif fmt=="AVIF":
        a=imagecodecs.avif_decode(path.read_bytes())
        check(a.dtype==np.uint16 and a.max()<=1023,"AVIF 采样超出 10 位范围")
        for y in range(0,len(a),256):
            a[y:y+256]=(a[y:y+256].astype(np.uint32)*65535+511)//1023
    else:
        a=psd_flat.read(path,True)
    a=orient(a,meta["orientation"])
    check(a.dtype==np.uint16 and a.shape[:2]==(meta["height"],meta["width"]),"高精度解码尺寸或位深不匹配")
    return a


def native16(path,meta,working_profile="sRGB",legacy=False):
    a=native_samples(path,meta)
    icc=extras(path)[0]["icc_profile"] if meta["icc_sha256"] else None
    return to_working(a,meta,icc,working_profile,legacy)


def to_working(a,meta,icc,working_profile,legacy=False):
    dst=work.profile(working_profile)
    if a.ndim==2 or a.shape[2]<=2:
        gray=a if a.ndim==2 else a[:,:,0]
        if icc:
            rgb=convert16(gray,icc,dst,space="gray",legacy=legacy)
        else:
            linear=(np.arange(65536)/65535)**2.2
            lut=np.rint(65535*np.where(linear<=.0031308,12.92*linear,1.055*linear**(1/2.4)-.055)).astype(np.uint16)
            rgb=convert16(np.repeat(lut[gray][:,:,None],3,axis=2),work.profile("sRGB"),dst,legacy=legacy)
        return np.dstack((rgb,a[:,:,1])) if a.ndim==3 and a.shape[2]==2 else rgb
    return convert16(a,icc or work.profile("sRGB"),dst,space="cmyk" if meta["mode"]=="CMYK" else "rgb",legacy=legacy)


def decoder_bytes(path,meta):
    data=np.fromfile(path,np.uint8)
    if meta["format"]=="TIFF" and meta["orientation"]!=1:
        # Disable libtiff's implicit rotation only in our private decoder buffer.
        order="little" if data[0]==73 else "big"
        def number(i,n):
            return int.from_bytes(data[i:i+n],order)
        check(number(2,2)==42,"不支持带方向的 BigTIFF")
        start=number(4,4)
        count=number(start,2)
        check(start+2+12*count<=len(data),"TIFF 目录截断")
        for i in range(start+2,start+2+12*count,12):
            if number(i,2)==274:
                check(number(i+2,2)==3 and number(i+4,4)==1,"TIFF 方向字段无效")
                data[i+8:i+10]=list((1).to_bytes(2,order))
                break
    return data


def decode16(path,meta):
    a=cv2.imdecode(decoder_bytes(path,meta),cv2.IMREAD_UNCHANGED)
    check(a is not None and a.dtype==np.uint16,"16 位解码失败")
    if a.ndim==3:
        a=cv2.cvtColor(a,cv2.COLOR_BGRA2RGBA if a.shape[2]==4 else cv2.COLOR_BGR2RGB)
    return a


def load(path,small=False,high_precision=False,*,working_profile="sRGB",legacy=False):
    work.validate(working_profile)
    check(high_precision or working_profile=="sRGB","广色域需要 16 位工作帧")
    meta=probe(path)
    fmt=meta["format"]
    if high_precision and fmt!="RAW" and meta["bit_depth"]>8:
        a=native16(path,meta,working_profile,legacy)
        if small and max(a.shape[:2])>1280:
            factor=1280/max(a.shape[:2])
            a=cv2.resize(a,None,fx=factor,fy=factor,interpolation=cv2.INTER_AREA)
        return a
    if fmt=="RAW":
        a=raw.frame(path,raw.recipe(path,sha(path)),working_profile=working_profile)
        check(a.shape[:2]==(meta["height"],meta["width"]),"显影尺寸不匹配")
        if high_precision:
            if small and max(a.shape[:2])>1280:
                factor=1280/max(a.shape[:2])
                return cv2.resize(a,None,fx=factor,fy=factor,interpolation=cv2.INTER_AREA)
            return a
        im=Image.fromarray(eight(a))
    elif fmt=="PSD" or meta["bit_depth"]==16:
        if fmt=="PSD":
            a=psd_flat.read(path,True)
        else:
            a=decode16(path,meta)
        a=orient(a,meta["orientation"])
        if meta["mode"].startswith(("L","I")) and not meta["icc_sha256"]:
            x=(np.arange(65536)/65535)**2.2
            lut=np.rint(65535*np.where(x<=.0031308,12.92*x,1.055*x**(1/2.4)-.055)).astype(np.uint16)
            gray=lut[a if a.ndim==2 else a[:,:,0]]
            rgb=np.repeat(gray[:,:,None],3,axis=2)
            a=np.dstack((rgb,a[:,:,3])) if a.ndim==3 and a.shape[2]==4 else rgb
            meta["mode"]="RGBA" if a.shape[2]==4 else "RGB"
        check(a.shape[:2]==(meta["height"],meta["width"]),"图片方向不匹配")
        if a.ndim==2:
            a=np.repeat(a[:,:,None],3,axis=2)
        im=Image.frombytes(meta["mode"] if fmt=="PSD" else ("RGBA" if a.shape[2]==4 else "RGB"),
                           (a.shape[1],a.shape[0]),eight(a).tobytes())
        im.info.update(extras(path)[0])
    elif fmt=="TIFF" and meta["orientation"]!=1:
        with Image.open(io.BytesIO(decoder_bytes(path,meta))) as source:
            im=Image.fromarray(orient(np.array(source),meta["orientation"]))
            im.info.update(source.info)
    else:
        with Image.open(path) as source:
            if small and fmt=="JPEG":
                scale=min(1,1280/max(source.size))
                source.draft("RGB",tuple(max(1,round(n*scale)) for n in source.size))
            if small:
                source.thumbnail((1280,1280),Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(source,in_place=True)
            im=source.copy()
    if small:
        im.thumbnail((1280,1280),Image.Resampling.LANCZOS)
    icc=im.info.get("icc_profile")
    if working_profile!="sRGB":
        # Expand samples before ICC conversion. Avoid an intermediate 8-bit sRGB transform.
        return to_working(np.array(im,dtype=np.uint16)*257,meta,icc,working_profile,legacy)
    alpha=im.getchannel("A") if "A" in im.getbands() else None
    if meta["mode"].startswith(("I","L")):
        im=im.convert("L")
        if not icc:
            x=(np.arange(256)/255)**2.2
            im=im.point(np.rint(255*np.where(x<=.0031308,12.92*x,1.055*x**(1/2.4)-.055)).tolist())
    if icc:
        # Keep the historical transform for existing 8-bit RGB JPEG/PNG recipes.
        legacy=fmt in ("JPEG","PNG") and meta["bit_depth"]==8 and im.mode in ("RGB","RGBA")
        im=ImageCms.profileToProfile(im,profile(icc),SRGB,outputMode="RGB",
             renderingIntent=0 if legacy else 1,flags=0 if legacy else ImageCms.Flags.BLACKPOINTCOMPENSATION)
    elif im.mode=="L":
        im=im.convert("RGB")
    if alpha is not None:
        im.putalpha(alpha)
    return np.array(im,dtype=np.uint16)*257 if high_precision else np.array(im)

