"""Check the five M1.2 fits against the saved M1 and M1.1 study."""
import argparse
from pathlib import Path
import tempfile
import zipfile

from PIL import Image
from retouch import display, load, metadata, write_json
from studio import read, overview
from style_core import digest, sampled, region_loss, target_regions
from style_m11 import restore_maps
from region_grade import check, np, grid_indices
from style_curves import render
from review_m11 import sheet


def inspect_run(run,src,image,roi,hashes):
    report = read(run/"report.json")
    recipe = read(run/"recipe.json")
    check(report["source"]==recipe["source"]==src,"source mismatch")
    check(not report["guards_failed"] and report["full_written"],"missing accepted render")
    check(recipe["maps"]==hashes,"different semantic masks from M1.1")
    maps = restore_maps(run/"recipe.json",hashes)
    check(digest(recipe["profile"])==recipe["profile_digest"],"profile mismatch")
    check(digest(read(run/"style.json"))==recipe["profile"]["style_digest"],"style mismatch")
    full = load(run/"retouched.png",False)
    check(full.shape==image.shape,"size mismatch")
    left,top,right,bottom = roi
    crop = render(image,maps,recipe["profile"],roi)
    check(np.array_equal(crop,full[top:bottom,left:right]),"replay crop mismatch")
    protected = 0
    xs = grid_indices(image.shape[1])
    for y in range(0,len(image),256):
        before = image[y:y+256]
        after = full[y:y+256]
        ys = grid_indices(len(image),y,y+len(before))
        fixed = maps[1][np.ix_(ys,xs)]==0
        if before.shape[2]==4:
            check(np.array_equal(before[:,:,3],after[:,:,3]),"alpha changed")
            fixed |= before[:,:,3]!=255
        check(not (np.any(before!=after,axis=2) & fixed).any(),"protected pixel changed")
        protected += int(fixed.sum())
    return report,full,display(crop),protected


def review(opt,folder):
    src = metadata(opt.input)[0]
    image = load(opt.input,False)
    old = read(opt.m11/"review/summary.json")
    check(src==old["source"],"baseline input mismatch")
    roi = old["roi"]
    left,top,right,bottom = roi
    thumb,face = display(overview(image)),display(image[top:bottom,left:right])
    info,_,masks = sampled(image,opt.gpu)
    stride = info["stride"]
    rows,faces,stats,refs = [],[],[],[]
    with zipfile.ZipFile(folder/"presets.zip","x",zipfile.ZIP_DEFLATED) as archive:
        for row in old["rows"]:
            i = row["index"]
            run = opt.study/f"fit{i}"
            prev = opt.m11/f"fit{i}"
            m1 = opt.m1/f"fit{i}"
            ref = read(m1/"reference.json")
            refs.append(ref["source"]["sha256"])
            hashes = read(prev/"recipe.json")["maps"]
            report,full,crop,count = inspect_run(run,src,image,roi,hashes)
            check(report["references"]==refs[-1:] and read(prev/"report.json")["reference"]["source"]
                  ==ref["source"]==metadata(opt.m1/f"subject{i}.png")[0],"wrong reference")
            targets = target_regions(info["regions"],ref["regions"],["global","face_skin"])
            distance = region_loss(full[stride//2::stride,stride//2::stride,:3],masks,targets)
            metric = report["metrics"]["face_skin"]
            stats.append(dict(index=i,m1=row["old_distance"],m11=row["new_distance"],m12=distance,
                         m11_ab=row["new_ab"],m12_ab=metric["ab_drift"],m11_L=row["new_L"],
                         m12_L=metric["delta_L50"],protected_pixels=count))
            with Image.open(opt.m1/f"subject{i}.png") as im:
                tile = im.convert("RGB")
                tile.thumbnail((380,420))
            with Image.open(prev/"preview.jpg") as im:
                rows.append([tile,thumb,im.copy(),display(overview(full))])
            del full
            with Image.open(prev/"retouched.png") as im:
                faces.append([tile,face,display(np.asarray(im.crop(roi))),crop])
            for name in ("profile.json","style.json"):
                archive.write(run/name,f"ref-{i:02d}/"+name)
        pooled = opt.study/"pooled"
        report,full,crop,count = inspect_run(pooled,src,image,roi,hashes)
        check(report["references"]==refs,"pooled reference mismatch")
        for name in ("profile.json","style.json"):
            archive.write(pooled/name,"pooled/"+name)
    labels = ["Reference","Original","M1.1","M1.2"]
    sheet(rows,labels,294,362,folder/"overview.png")
    sheet(faces,labels,310,310,folder/"faces.png")
    means = {k:float(np.mean([r[k] for r in stats])) for k in ("m1","m11","m12","m11_ab","m12_ab")}
    write_json(folder/"summary.json",dict(source=src,roi=roi,rows=stats,means=means,
               pooled=dict(protected_pixels=count,warnings=report["warnings"],face=report["metrics"]["face_skin"])))
    print(means)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("input","m1","m11","study","out"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--gpu",default="RTX 2060")
    options = parser.parse_args()
    check(not options.out.exists(),"output already exists")
    options.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=options.out.parent) as scratch:
        dest = Path(scratch)/"review"
        dest.mkdir()
        review(options,dest)
        dest.rename(options.out)
