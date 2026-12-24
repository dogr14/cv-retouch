"""Recheck native renders, held-out poses, calibration metrics and CPU replay."""
import argparse
import json
from pathlib import Path
from PIL import Image
from retouch import load, metadata, write_json
from studio import read
from pearl_detail import np, check, grid_indices, FACE, cv2
from style_m14 import frozen, restore, VERSION
from review_m11 import sheet


def review(study,previous,inputs,manual):
    rows=[]
    cards=[]
    for n in ("2692","2709","2718"):
        folder=study/n
        source=metadata(inputs/("DSC_"+n+".png"))[0]
        rec,maps=frozen(folder/"recipe.json",source,VERSION)
        old=read(previous/n/"recipe.json")
        check(rec["base"]==old["profile"]["parameters"] and rec["maps"]==old["maps"]
              and source==old["source"],"different M1.3 baseline")
        report=read(folder/"report.json")
        check(report["full_written"] and not report["guards_failed"],"missing accepted render")
        check(("fit" in report)==(n=="2692"),"unexpected calibration image")
        events=[json.loads(x) for x in (folder/"events.jsonl").read_text(encoding="utf8").splitlines()]
        check(len(events)==7 and all((folder/file).exists() for e in events for file in e["evidence"]),
              "missing notebook evidence")
        old_img=load(previous/n/"retouched.png",False)
        new=load(folder/"retouched.png",False)
        check(old_img.shape==new.shape,"image dimensions changed")
        if new.shape[2]==4:
            check(np.array_equal(old_img[:,:,3],new[:,:,3]),"alpha changed")
        diff=np.any(old_img!=new,axis=2)
        l,t,r,b=rec["crop"]
        count=int(diff.sum())
        check(count==report["detail_pixels"]==int(diff[t:b,l:r].sum()),"change outside face")
        ix=np.ix_(grid_indices(len(new),t,b),grid_indices(new.shape[1],l,r))
        ids,weight=[z[ix] for z in maps]
        check(not diff[t:b,l:r][ids!=FACE].any(),"non-face changed")
        if rec["mode"]=="detail":
            layers=restore(folder/"recipe.json",rec,rec["crop"])
            check(not diff[t:b,l:r][layers.max(axis=2)==0].any(),"change outside layers")
            pts=np.rint(np.array(rec["landmarks"])*[new.shape[1]-1,len(new)-1]).astype(np.int32)-[l,t]
            locked=np.zeros(ids.shape,np.uint8)
            for start,end in ((17,22),(22,27),(36,42),(42,48),(60,68)):
                cv2.fillPoly(locked,[pts[start:end].astype(np.int32)],1)
            check(not diff[t:b,l:r][locked==1].any(),"eye, brow or inner mouth changed")
        else:
            check(not count,"side pose changed")
        item=dict(image=n,mode=report["detail_mode"],changed=count,face=report["metrics"]["face_skin"],
                  params=rec["profile"]["parameters"],warnings=report["warnings"])
        if n=="2692":
            check(metadata(manual)[0]==report["fit"]["target"],"wrong manual target")
            target=load(manual,False)[t:b,l:r,:3].copy()
            selected=(ids==FACE)&(weight>=128)
            if new.shape[2]==4:
                selected &= new[t:b,l:r,3]==255
            def mae(image):
                return float(np.mean(np.abs(image[t:b,l:r,:3][selected].astype(np.float32)-target[selected])))
            item["mae"]=[mae(old_img),mae(new)]
            item["samples"]=int(selected.sum())
            item["replay_equal"]=np.array_equal(new,load(study/"replay/retouched.png",False))
            check(item["replay_equal"],"replay mismatch")
        rows.append(item)
        with Image.open(folder/"face.png") as im:
            w=im.width//(4 if n=="2692" else 3)
            cards.append([im.crop((i*w,0,(i+1)*w,im.height)) for i in range(3)])
        del old_img,new,diff
    check(not (study/"review").exists(),"review already exists")
    dest=study/"review"
    dest.mkdir()
    sheet(cards,["Original","M1.3","M1.4"],440,440,dest/"faces.png")
    write_json(dest/"summary.json",dict(rows=rows))
    print(json.dumps(rows))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study",required=True,type=Path)
    p.add_argument("--previous",default=Path("local/processed/m13-study-02"),type=Path)
    p.add_argument("--inputs",default=Path("local/inputs"),type=Path)
    p.add_argument("--manual",default=Path("local/processed/pearl2692-body-01/final/DSC_2692_pearl_body.png"),type=Path)
    review(**vars(p.parse_args()))
