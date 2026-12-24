"""Compare the three native test renders with the hand-placed DSC_2692 reference."""
from pathlib import Path
import argparse
import tempfile
from PIL import Image
from retouch import display, load, metadata, write_json
from studio import read, overview
from review_m11 import sheet
from style_m11 import restore_maps
from style_m13 import check_pixels
from region_grade import np, check, features, samples


def review(opt,folder):
    faces,portraits,stats=[],[],[]
    for index,n in enumerate((2692,2709,2718)):
        path=opt.study/str(n)
        src=opt.inputs/f"DSC_{n}.png"
        report=read(path/"report.json")
        recipe=read(path/"recipe.json")
        check(metadata(src)[0]==report["source"]==recipe["source"],"wrong source")
        check(report["full_written"] and not report["guards_failed"],"rejected render")
        maps=restore_maps(path/"recipe.json",recipe["maps"])
        orig=load(src,False)
        full=load(path/"retouched.png",False)
        with Image.open(path/"delta.png") as im:
            check(check_pixels(orig,full,maps,np.array(im))==report["pixels"],"unexpected changed pixels")
        x,y,r,b=report["crop"]
        row=[display(im[y:b,x:r]) for im in (orig,full)]
        faces.append(row)
        portraits.append([display(overview(im)) for im in (orig,full)])
        stats.append(dict(image=n,mode=report["mode"],metrics=report["metrics"],pixels=report["pixels"]))
        if index==0:
            manual=load(opt.manual,False)
            check(manual.shape==orig.shape and np.array_equal(manual[:,:,3],orig[:,:,3]),"manual frame mismatch")
            baseline=[row[0],display(manual[y:b,x:r]),row[1]]
            sheet([baseline],["Source","Hand-registered","Automatic"],520,520,folder/"baseline.png")
            data={}
            for tag,im in (("source",orig),("manual",manual),("automatic",full)):
                parts=samples(im,maps)
                data[tag]={k:{j:v for j,v in features(rgb).items() if j in ("L50","a50","b50","n")}
                           for k,(rgb,_) in parts.items()}
            stats[0]["same_mask"]=data
            del manual
        del orig,full
    sheet(faces,["Source","M1.3"],490,490,folder/"faces.png")
    sheet(portraits,["Source","M1.3"],355,510,folder/"portraits.png")
    write_json(folder/"summary.json",dict(rows=stats))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study",type=Path,required=True)
    p.add_argument("--inputs",type=Path,default=Path("local/inputs"))
    p.add_argument("--manual",type=Path,default=Path("local/processed/pearl2692-body-01/final/DSC_2692_pearl_body.png"))
    opt=p.parse_args()
    check(not (opt.study/"review").exists(),"review exists")
    with tempfile.TemporaryDirectory(dir=opt.study) as tmp:
        folder=Path(tmp)/"review"
        folder.mkdir()
        review(opt,folder)
        folder.rename(opt.study/"review")
