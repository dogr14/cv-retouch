"""Full-size RGB master and delivery codecs that keep native samples."""
import struct
import zlib

import imagecodecs
import tifffile
from PIL import Image

from retouch_core import check, cv2, np
from working_color import BUILTINS, profile

MASTER="retouched16.png"
SOFTWARE="CV Retouch M4.6"


def resize(pixels,size,method):
    if pixels.shape[1::-1]==size:
        return pixels
    kernel=cv2.INTER_CUBIC if method=="bicubic" else cv2.INTER_LANCZOS4
    # Prefilter large reductions, and interpolate straight alpha in premultiplied space.
    def scale(channel):
        h,w=channel.shape
        if min(w/size[0],h/size[1])>2:
            channel=cv2.resize(channel,(size[0]*2,size[1]*2),interpolation=cv2.INTER_AREA)
        return cv2.resize(channel,size,interpolation=kernel)
    result=np.empty((size[1],size[0],pixels.shape[2]),np.uint16)
    if pixels.shape[2]==3:
        for k in range(3):
            result[:,:,k]=scale(pixels[:,:,k])
    else:
        alpha=pixels[:,:,3].astype(np.float32)/65535
        coverage=scale(alpha)
        result[:,:,3]=np.rint(coverage*65535).clip(0,65535)
        for k in range(3):
            c=scale(pixels[:,:,k]*alpha)
            c[coverage<=0]=0
            np.divide(c,coverage,out=c,where=coverage>0)
            result[:,:,k]=np.rint(c).clip(0,65535)
    return result


def chunk(tag,data):
    return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))


def png(path,pixels,icc,level=3,dpi=None,exif=None,xmp=None):
    # Insert ancillary chunks immediately after IHDR. Pillow converts RGB16 to RGB8 on save.
    buf=memoryview(imagecodecs.png_encode(pixels,level=level))
    check(buf[12:16]==b"IHDR" and buf[24]==16,"PNG 编码器未输出 16 位")
    with path.open("xb") as f:
        f.write(buf[:33])
        f.write(chunk(b"iCCP",b"ICC\0\0"+zlib.compress(icc)))
        if dpi:
            ppm=round(dpi/.0254)
            f.write(chunk(b"pHYs",struct.pack(">IIB",ppm,ppm,1)))
        if exif:
            f.write(chunk(b"eXIf",exif.removeprefix(b"Exif\0\0")))
        if xmp:
            xmp.decode("utf8")
            f.write(chunk(b"iTXt",b"XML:com.adobe.xmp\0\0\0\0\0"+xmp))
        f.write(buf[33:])


def write_master(folder,pixels,icc):
    check(pixels.dtype==np.uint16 and pixels.ndim==3 and pixels.shape[2] in (3,4),"需要 16 位 RGB/RGBA 工作帧")
    path=folder/MASTER
    png(path,pixels,icc)
    check(np.array_equal(imagecodecs.png_decode(path.read_bytes()),pixels),"16 位母版回读不一致")


def read_master(folder,*,with_icc=False):
    path=folder/MASTER
    check(path.is_file() and path.resolve()==path.absolute(),"缺少 16 位精修母版，请从原片重新渲染")
    with Image.open(path) as im:
        check(im.width*im.height<=60_000_000 and im.format=="PNG" and im.mode in ("RGB","RGBA"),
              "无效的 16 位母版")
        icc=im.info.get("icc_profile")
    a=imagecodecs.png_decode(path.read_bytes())
    check(a.dtype==np.uint16,"禁止从 8 位成片生成高精度输出")
    return (a,icc) if with_icc else a


def tiff(path,pixels,icc,compression,dpi,xmp,iptc,software):
    extras=[(274,"H",1,1,False)]
    for tag,data in ((700,xmp),(33723,iptc)):
        if data:
            check(isinstance(data,bytes),"TIFF 元数据类型不支持")
            extras.append((tag,"B",len(data),data,False))
    with path.open("xb") as f:
        tifffile.imwrite(f,pixels,photometric="rgb",metadata=None,software=software,
                         resolution=(dpi,dpi),resolutionunit="INCH",iccprofile=icc,extratags=extras,
                         extrasamples=["UNASSALPHA"] if pixels.shape[2]==4 else None,
                         compression=None if compression=="none" else compression,maxworkers=2)


def avif(path,pixels,bits,opts,icc):
    fmt=imagecodecs.AVIF
    lossless=opts.get("lossless",False)
    sub=opts.get("subsampling","4:4:4")
    chroma={"4:4:4":fmt.PIXEL_FORMAT.YUV444,"4:2:2":fmt.PIXEL_FORMAT.YUV422,"4:2:0":fmt.PIXEL_FORMAT.YUV420}
    if bits==10:
        # libavif expects 10 significant bits in the low end of each uint16.
        for y in range(0,len(pixels),256):
            tile=pixels[y:y+256]
            tile[:]=(tile.astype(np.uint32)*1023+32767)//65535
    data=imagecodecs.avif_encode(pixels,bitspersample=bits,level=100 if lossless else opts.get("quality",85),
         speed=opts.get("speed",6),pixelformat=chroma[sub],numthreads=2,iccprofile=icc,
         matrix=fmt.MATRIX_COEFFICIENTS.IDENTITY if lossless else fmt.MATRIX_COEFFICIENTS.BT709)
    with path.open("xb") as f:
        f.write(data)


def verify(path,expected,spec,icc,exif,xmp,dpi,iptc):
    """Decode independently of the display proxy. Check all native samples for lossless formats."""
    import source_io as source
    import psd_flat
    fmt=spec["format"]
    bits=spec["bit_depth"]
    meta=source.probe(path,limit=2*1024**3)
    info,ex=source.extras(path)
    check(meta["bit_depth"]==bits and meta["orientation"]==1 and info.get("icc_profile")==icc
          and (meta["height"],meta["width"])==expected.shape[:2],"成片位深、方向、ICC 或尺寸不一致")
    if fmt=="png":
        actual=source.decode16(path,meta)
    elif fmt=="tiff":
        actual=source.tiff_samples(path)
    elif fmt in ("psd","psb"):
        actual=psd_flat.read(path,True)
    else:
        actual=imagecodecs.avif_decode(path.read_bytes())
    # libavif omits a uniformly opaque alpha plane. Its implicit alpha is exactly full scale.
    if fmt=="avif" and expected.shape[2]==4 and actual.ndim==3 and actual.shape[2]==3:
        check(np.all(expected[:,:,3]==(1<<bits)-1),"AVIF 丢失透明度")
        expected=expected[:,:,:3]
    check(actual.shape==expected.shape and actual.dtype==expected.dtype,"高精度成片通道或采样不一致")
    if fmt!="avif" or spec["options"].get("lossless"):
        check(np.array_equal(actual,expected),"无损成片回读像素不一致")
    elif actual.shape[2]==4:
        check(np.array_equal(actual[:,:,3],expected[:,:,3]),"AVIF 透明度回读不一致")
    if fmt!="avif":
        check(abs(info["dpi"][0]-dpi)<1,"DPI 回读不一致")
        if exif:
            check(ex.get(305)==SOFTWARE,"EXIF 回读不一致")
        if xmp:
            check(info.get("xmp")==xmp,"XMP 回读不一致")
        if iptc:
            check(info.get("iptc")==iptc,"IPTC 回读不一致")

