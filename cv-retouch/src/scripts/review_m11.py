"""Reassess M1.1 full-size runs on a previous M1 series' unchanged metric."""
import argparse
from pathlib import Path
import tempfile
import zipfile
from PIL import Image, ImageDraw

from retouch import display, load, metadata, write_json
from studio import read, ICC
from style_core import sampled, region_loss, target_regions, render as render_m1
from style_m11 import restore_maps
from region_grade import check, grid_indices, np, render


def sheet(rows,labels,width,height,path):
    pad = 6
    canvas = Image.new("RGB",(len(labels)*width,34+len(rows)*height),(232,233,236))
    pen = ImageDraw.Draw(canvas)
    for j,label in enumerate(labels):
        pen.text((j*width+pad,9),label,fill="#1d242d")
    for i,row in enumerate(rows):
        for j,tile in enumerate(row):
            tile = tile.copy()
            tile.thumbnail((width-2*pad,height-2*pad),Image.Resampling.LANCZOS)
            left,top = j*width+(width-tile.width)//2,34+i*height+(height-tile.height)//2
            canvas.paste(tile,(left,top))
            if j==0:
                pen.rectangle((left,top,left+27,top+20),fill="#1d242d")
                pen.text((left+6,top+3),f"{i+1:02d}",fill="white")
    canvas.save(path,icc_profile=ICC)


def review(opt,folder):
    src = metadata(opt.input)[0]
    orig = load(opt.input,False)
    info,sample,masks = sampled(orig,opt.gpu)
    stride = info["stride"]
    x,y,w,h = opt.crop
    roi = x,y,x+w,y+h
    before = orig[y:y+h,x:x+w].copy()
    rows,faces,stats = [],[],[]
    with zipfile.ZipFile(folder/"profiles.zip","x",zipfile.ZIP_DEFLATED) as archive:
        for i,run in enumerate(opt.runs,1):
            old = opt.previous/f"fit{i}"
            report = read(run/"report.json")
            check(report["source"]==src==read(old/"source.json")["source"],"source mismatch")
            ref = read(old/"reference.json")
            check(report["reference"]["source"]==ref["source"],"reference mismatch")
            base = read(old/"direct.settings.json")
            check(report["m1_settings"]==base,"wrong M1 baseline")
            full = load(run/"retouched.png",False)
            check(orig.shape==full.shape,"size mismatch")
            if orig.shape[2]==4:
                check(np.array_equal(orig[:,:,3],full[:,:,3]),"alpha mismatch")
            recipe = read(run/"recipe.json")
            mapping = restore_maps(run/"recipe.json",recipe["maps"])
            frozen = {k:recipe["profile"]["regions"][k] for k in recipe["applied"]}
            crop = render(orig,mapping,frozen,roi)
            check(np.array_equal(crop,full[y:y+h,x:x+w]),"crop mismatch")
            # Check native protected and unselected pixels, independent of sampling.
            allowed = np.zeros(6,bool)
            from segment_gpu import LABELS
            for key in frozen:
                allowed[LABELS.index(key)] = True
            xs = grid_indices(orig.shape[1])
            protected_count = 0
            for top in range(0,len(orig),256):
                block = orig[top:top+256]
                ys = grid_indices(len(orig),top,top+len(block))
                ids,weight = [a[np.ix_(ys,xs)] for a in mapping]
                fixed = (weight==0) | ~allowed[ids]
                if block.shape[2]==4:
                    fixed |= block[:,:,3]<255
                diff = np.any(block!=full[top:top+256],axis=-1)
                check(not (diff & fixed).any(),"protected pixel changed")
                protected_count += int(fixed.sum())
            targets = target_regions(info["regions"],ref["regions"],["global","face_skin"])
            def score(rgb):
                return region_loss(rgb,masks,targets)
            old_loss = score(render_m1(sample,base))
            check(abs(old_loss-read(old/"report.json")["metrics"]["fitted"])<.001,
                  "cannot reproduce previous metric")
            new_loss = score(full[stride//2::stride,stride//2::stride,:3])
            v = report["metrics"]["face_skin"]
            stats.append(dict(index=i,old_distance=old_loss,new_distance=new_loss,
                              old_L=v["m1"]["delta_L50"],new_L=v["regional"]["delta_L50"],
                              old_ab=v["m1"]["ab_drift"],new_ab=v["regional"]["ab_drift"],
                              checked_protected_pixels=protected_count,evaluations=report["evaluations"],
                              warnings=report["warnings"]))
            with Image.open(opt.previous/f"subject{i}.png") as subject:
                tile=subject.convert("RGB")
                tile.thumbnail((380,420))
            with Image.open(run/"compare.jpg") as compare:
                rows.append([tile]+[compare.crop((j*400,26,(j+1)*400,510)) for j in range(3)])
            faces.append([tile,display(before),display(render_m1(before,base)),display(crop)])
            archive.write(run/"profile.json",f"ref-{i:02d}/profile.json")
            del full
    sheet(rows,["Reference crop","Original","M1","M1.1"],294,362,folder/"overview.png")
    sheet(faces,["Reference crop","Original","M1","M1.1"],310,310,folder/"faces.png")
    write_json(folder/"summary.json",dict(source=src,roi=list(roi),rows=stats))
    print("Verified",len(stats),"runs")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--runs",type=Path,nargs="+",required=True)
    parser.add_argument("--previous",type=Path,required=True)
    parser.add_argument("--crop",type=int,nargs=4,required=True,metavar=("X","Y","W","H"))
    parser.add_argument("--gpu",default="RTX 2060")
    parser.add_argument("--out",type=Path,required=True)
    options=parser.parse_args()
    check(not options.out.exists(),"output already exists")
    options.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=options.out.parent) as scratch:
        dest=Path(scratch)/"review"
        dest.mkdir()
        review(options,dest)
        dest.rename(options.out)
