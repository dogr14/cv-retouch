"""RGB working spaces shared by RAW, grading, recipe replay and delivery."""
from functools import lru_cache

import imagecodecs
import numpy as np
from PIL import ImageCms

SRGB=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
BUILTINS={"Display P3":"displayp3","Adobe RGB (1998)":"adobergb","Rec. 2020":"rec2020"}
# Relative luminance of the linear D65 primaries. Keep the original sRGB coefficients.
WEIGHTS={"sRGB":(.2126,.7152,.0722),
         "Display P3":(.22897456,.69173852,.07928692),
         "Adobe RGB (1998)":(.29734498,.62736357,.07529145),
         "Rec. 2020":(.2627,.6780,.0593)}


def validate(name):
    if type(name)!=str or name not in WEIGHTS:
        raise ValueError("不支持的工作色域")
    return name


@lru_cache(maxsize=len(WEIGHTS))
def profile(name):
    validate(name)
    return SRGB.tobytes() if name=="sRGB" else imagecodecs.cms_profile(BUILTINS[name])


def same_profile(a,b):
    # Generated ICC headers carry a creation time and optional profile ID.
    return a==b or (len(a)==len(b)>=128 and a[:24]==b[:24] and a[36:84]==b[36:84] and a[100:]==b[100:])


def identify(icc):
    if icc:
        for name in WEIGHTS:
            if same_profile(icc,profile(name)):
                return name
    raise ValueError("16 位母版缺少可识别的工作色域 ICC")


def recipe_space(recipe):
    if "icc_transform" in recipe:
        if recipe.get("working_depth")!=16 or recipe["icc_transform"]!="direct":
            raise ValueError("无效的 ICC 转换版本")
    if "working_profile" in recipe and recipe.get("working_depth")!=16:
        raise ValueError("工作色域需要 16 位工作帧")
    return validate(recipe.get("working_profile","sRGB"))


def bind(opt,recipe,report):
    """An explicit high-depth export can re-render a recipe in another space."""
    saved=recipe_space(recipe)
    requested=getattr(opt,"working_profile",None)
    name=saved if requested is None else validate(requested)
    # Replay pre-M4.6 masters with their original interpolation. A new working
    # space explicitly requested in an export spec starts a new render.
    legacy=recipe.get("working_depth")==16 and "icc_transform" not in recipe and requested is None
    report.update(working_depth=16,working_profile=name,icc_transform="legacy" if legacy else "direct")
    if name!="sRGB":
        info=report["input_info"].copy()
        if info["format"]=="RAW":
            info["color"]="LibRaw to "+name
        elif info.get("icc_sha256"):
            info["color"]="ICC to "+name
        else:
            info["color"]=("assumed Gray Gamma 2.2" if info["mode"].startswith(("L","I"))
                           else "assumed sRGB")+" to "+name
        info["warnings"]=[msg.replace("CMYK 已转换至 sRGB","CMYK 已转换至 "+name) for msg in info["warnings"]]
        report["input_info"]=info
    return name,legacy


def record(recipe,name,legacy):
    recipe["working_depth"]=16
    if not legacy:
        recipe["icc_transform"]="direct"
    if name=="sRGB":
        recipe.pop("working_profile",None)
    else:
        recipe["working_profile"]=name


def linear(x,name):
    if name=="Adobe RGB (1998)":
        return x**(563/256)
    if name=="Rec. 2020":
        # The bundled SDR Rec. 2020 ICC uses a Rec. 709 transfer function.
        return np.where(x<.081,x/4.5,((x+.099)/1.099)**(1/.45))
    return np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)


def encode(x,name):
    if name=="Adobe RGB (1998)":
        return x**(256/563)
    if name=="Rec. 2020":
        return np.where(x<.018,4.5*x,1.099*x**.45-.099)
    return np.where(x<=.0031308,12.92*x,1.055*x**(1/2.4)-.055)
