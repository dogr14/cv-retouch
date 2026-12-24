"""Read-only RGB preview of an isolated, verified delivery."""
import base64
from io import BytesIO

from PIL import Image

import export_image as export
import precision_io as precision
import psd_flat
import source_io as source
import working_color as work
from retouch_core import check,np

DISPLAYS=("sRGB","Display P3")
LONG_EDGE=1280


def options(data):
    check(data.keys()<={"action","id","revision","spec","display_profile","images","retain","proof_token"}
          and "spec" in data and type(data.get("retain",False))==bool
          and not ("retain" in data and "proof_token" in data),
          "打样需要成片规格和当前处理版本")
    display=data.get("display_profile","sRGB")
    images=data.get("images",True)
    check(display in DISPLAYS and type(images)==bool,"无效的打样显示设置")
    return dict(display=display,images=images)


def png(image,icc=None):
    buf=BytesIO()
    image.save(buf,"PNG",compress_level=3,icc_profile=icc)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def proxy(frame,icc,display_icc):
    """Reduce in the native color space; send only fresh, tagged RGB(A) previews."""
    size=export.output_size(frame.shape[1::-1],dict(mode="long_edge",long_edge=LONG_EDGE))
    if frame.dtype==np.uint8:
        image=Image.fromarray(frame)
        if image.size!=size:
            image=image.resize(size,Image.Resampling.LANCZOS)
        reduced=np.array(image,dtype=np.uint16)*257
    else:
        reduced=precision.resize(frame,size,"lanczos")
    pixels=source.eight(source.convert16(reduced,icc,display_icc))
    if pixels.shape[2]==4:
        pixels[pixels[:,:,3]==0,:3]=0
    return png(Image.fromarray(pixels),display_icc)


def overlay(mask):
    if mask is None or not mask.any():
        return None
    pixels=np.zeros((*mask.shape,4),np.uint8)
    pixels[mask]=[255,45,142,192]
    return png(Image.fromarray(pixels))


def composite(path,spec):
    # The workbench already verified the encoded file. Read its actual samples,
    # including matte, resampling, quantization and any lossy compression.
    if spec["bit_depth"]>8:
        return source.native_samples(path,source.probe(path,limit=2*1024**3))
    if spec["format"] in ("psd","psb"):
        return psd_flat.read(path,True)
    with Image.open(path) as im:
        return np.array(im)


def inspect(folder,manifest,*,display,images):
    spec=manifest["spec"]
    target=folder/spec["filename"]
    output_icc=source.extras(target)[0]["icc_profile"]
    display_icc=work.profile(display)
    if spec["bit_depth"]>8:
        master,master_icc=precision.read_master(folder,with_icc=True)
    else:
        with Image.open(folder/"retouched.png") as im:
            master=np.array(im)
        master_icc=work.profile("sRGB")
    color=spec["color"]
    samples=export.gamut_grid(master)
    screen=export.gamut_mask(samples,master_icc,display_icc)
    check(screen is not None,"无法计算显示色域的偏差")
    delivery=export.gamut_mask(samples,master_icc,output_icc,export.INTENTS.index(color["intent"]),color["bpc"])
    stats=dict(samples=len(samples[0]),threshold=export.GAMUT_THRESHOLD,
               display_changed=int(screen.sum()),output_changed=None if delivery is None else int(delivery.sum()))
    result=dict(spec=spec,working_profile=manifest["working_profile"],display_profile=display,
                master_dimensions=master.shape[1::-1],dimensions=manifest["dimensions"],
                bytes=target.stat().st_size,gamut=stats,warnings=manifest["warnings"])
    if images:
        reference=proxy(master,master_icc,display_icc)
        del master
        try:
            output=proxy(composite(target,spec),output_icc,display_icc)
        except precision.imagecodecs.CmsError as e:
            raise ValueError("输出 ICC 无法转换到显示色域，请更换支持回读的 ICC") from e
        result["images"]=dict(master=reference,output=output,display_mask=overlay(screen),output_mask=overlay(delivery))
    return result
