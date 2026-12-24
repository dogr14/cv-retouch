"""Bounded Photoshop composite reader. Only write our own explicit raster layers."""
import struct
import zlib
import numpy as np
from retouch_core import check


def read(path, pixels=False):
    with path.open("rb") as f:
        def take(n):
            b=f.read(n)
            check(len(b)==n,"PSD 数据截断")
            return b

        def number(n):
            return int.from_bytes(take(n),"big")

        magic,v,c,h,w,bits,mode=struct.unpack(">4sH6xHIIHH",take(26))
        check(magic==b"8BPS" and v in (1,2) and 2<=min(w,h) and w*h<=60000000
              and bits in (8,16) and (mode,c) in ((3,3),(3,4),(4,4)),"PSD 尺寸、通道或位深不支持")
        f.seek(number(4),1)
        end=number(4)+f.tell()
        check(end<=path.stat().st_size,"PSD 资源截断")
        info={}
        while f.tell()<end:
            check(take(4)==b"8BIM","PSD 资源标识错误")
            tag=number(2)
            length=number(1)
            f.seek(length+(length+1)%2,1)
            n=number(4)
            if tag in (1039,1005,1058,1060):
                check(n<=4194304,"PSD 配置或元数据过大")
                data=take(n)
                if tag==1005:
                    info["dpi"]=[int.from_bytes(data[i:i+4],"big")/65536 for i in (0,8)]
                else:
                    info[{1039:"icc_profile",1058:"exif",1060:"xmp"}[tag]]=data
            else:
                f.seek(n,1)
            f.seek(n%2,1)
        check(f.tell()==end,"PSD 资源长度错误")
        size=4*v
        stop=number(size)+f.tell()
        if f.tell()+size+2<=stop and number(size):
            check(abs(int.from_bytes(take(2),"big",signed=True))<=10000,"PSD 图层过多")
        check(stop<path.stat().st_size,"缺少 PSD 合成图")
        f.seek(stop)
        compression=number(2)
        check(compression<=3,"PSD 压缩不支持")
        if not pixels:
            return (w,h),bits,"CMYK" if mode==4 else ("RGBA" if c==4 else "RGB"),info
        stride=w*bits//8
        total=c*h*stride
        if compression==0:
            raw=take(total)
        elif compression==1:
            lengths=np.frombuffer(take(c*h*2*v),dtype=f">u{2*v}")
            raw=bytearray()
            for length in lengths:
                row=take(int(length))
                start=len(raw)
                i=0
                while i<len(row):
                    k=row[i]
                    i+=1
                    if k<128:
                        check(i+k+1<=len(row),"PSD RLE 截断")
                        raw.extend(row[i:i+k+1])
                        i+=k+1
                    elif k>128:
                        raw.extend(row[i:i+1]*(257-k))
                        i+=1
                    check(len(raw)-start<=stride,"PSD RLE 越界")
                check(len(raw)-start==stride,"PSD RLE 行长度错误")
        else:
            dec=zlib.decompressobj()
            raw=dec.decompress(f.read(),total+1)
            check(dec.eof and len(raw)==total,"PSD ZIP 长度错误")
        a=np.frombuffer(raw,dtype=">u2" if bits==16 else "u1").reshape(c,h,w)
        if compression==3:
            a=np.cumsum(a,axis=2,dtype=np.uint16 if bits==16 else np.uint8)
        a=np.ascontiguousarray(a.transpose(1,2,0),dtype=np.uint16 if bits==16 else np.uint8)
        return ~a if mode==4 else a


def plane_blocks(a,index):
    for y in range(0,len(a),512):
        yield a[y:y+512,:,index].astype(">u2" if a.dtype==np.uint16 else "u1").tobytes()


def layer_records(a,version):
    """Two independent full-frame pixel layers, stored bottom to top."""
    h,w,c=a.shape
    size=4*version
    planes=[(-1,3)] if c==4 else []
    planes.extend((i,i) for i in range(3))
    records=struct.pack(">h",-2 if c==4 else 2)
    length=h*w*a.itemsize+2
    for name,flags in ((b"Original",2),(b"Retouched",0)):
        records+=struct.pack(">iiiiH",0,0,h,w,c)
        for channel,_ in planes:
            records+=struct.pack(">h",channel)+length.to_bytes(size,"big")
        extra=bytes(8)+struct.pack("B",len(name))+name
        extra+=bytes(-len(extra)%4)
        records+=struct.pack(">4s4sBBBBI",b"8BIM",b"norm",255,0,flags,0,len(extra))+extra
    payload=len(records)+length*c*2
    pad=bytes(-payload%4)
    info=(payload+len(pad)).to_bytes(size,"big")
    if a.itemsize==2:
        # High-depth layer info lives in a global Lr16 tagged block.
        prefix=bytes(size+4)+b"8BIMLr16"+info
        suffix=pad
    else:
        prefix=info
        suffix=pad+bytes(4)
    total=len(prefix)+payload+len(suffix)
    return total.to_bytes(size,"big")+prefix+records,planes,suffix


def layers(f,original,final,version,verify=False):
    header,planes,suffix=layer_records(final,version)
    def emit(b):
        if verify:
            check(f.read(len(b))==b,"PSD 图层回读不一致")
        else:
            f.write(b)
    emit(header)
    for layer in (original,final):
        check(layer.shape==final.shape and layer.dtype==final.dtype,"PSD 图层尺寸或位深不一致")
        for _,index in planes:
            emit(bytes(2))
            for block in plane_blocks(layer,index):
                emit(block)
    emit(suffix)


def write(path,im,icc,dpi,exif,xmp,original=None):
    def resource(tag,b):
        return struct.pack(">4sH2xI",b"8BIM",tag,len(b))+b+b"\0"*(len(b)%2)
    resources=resource(1039,icc)+resource(1005,struct.pack(">IHH",round(dpi*65536),1,1)*2)
    if exif:
        resources+=resource(1058,exif.removeprefix(b"Exif\0\0"))
    if xmp:
        resources+=resource(1060,xmp)
    a=np.asarray(im)
    h,w,c=a.shape
    bits=a.dtype.itemsize*8
    version=2 if path.suffix.lower()==".psb" else 1
    check(max(h,w)<=(300000 if version==2 else 30000) and c in (3,4) and bits in (8,16),"PSD 尺寸或颜色模式超出范围")
    with path.open("xb") as f:
        f.write(struct.pack(">4sH6xHIIHHII",b"8BPS",version,c,h,w,bits,3,0,len(resources)))
        f.write(resources)
        start=f.tell()
        if original is not None:
            layers(f,original,a,version)
        else:
            f.write(bytes(4*version))
        f.write(bytes(2))
        for i in range(c):
            for block in plane_blocks(a,i):
                f.write(block)
    if original is not None:
        with path.open("rb") as f:
            f.seek(start)
            layers(f,original,a,version,verify=True)

