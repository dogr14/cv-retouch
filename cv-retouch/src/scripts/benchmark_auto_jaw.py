"""Read-only regression on M3.6 inputs. Separate automatic and manual-assisted trials."""
import json
from pathlib import Path
import argparse
import numpy as np
from PIL import Image
import benchmark_shadow as ref
import jaw_auto
import jaw_edit
import jaw_optimize
import face_guard
import style_m14
from project_paths import CHECKS, INPUTS
from retouch_core import check


def run(out,*,parser="frozen",optimize=False):
    roots=sorted((CHECKS/"m36-curve-01").glob("DSC*"))
    check(len(roots)==7,"expected the seven M3.6 fixtures")
    out.mkdir(parents=True)
    rows=[]
    for root in roots:
        name=root.name
        ctx=face_guard.read(root/"context.json")
        source=INPUTS/(name+".png")
        sha=style_m14.metadata(source)[0]["sha256"]
        check(sha==ctx["source"]["sha256"],"source mismatch")
        if ctx["mode"]!="detail":
            rows.append(dict(photo=name,state="unchanged",reason="profile"))
            continue
        labels=np.array(Image.open(root/"labels.png"))
        frame=style_m14.load(source,False)
        detail=None
        if parser!="frozen":
            import jaw_detail
            detail=jaw_detail.prepare(frame,labels,ctx,parser)
            Image.fromarray(detail[0]).save(out/(name+"-labels.png"))
            Image.fromarray(detail[1].astype(np.uint8)*255).save(out/(name+"-guard.png"))
            (out/(name+"-model.json")).write_text(json.dumps(detail[2],indent=2),encoding="utf8")
        trials=[(side,None) for side in jaw_auto.SIDES]
        if name in ref.FIXED and (root/"selected"/"selection.png").is_file():
            trials.append(("right",np.array(Image.open(root/"selected"/"selection.png"))))
        for side,manual in trials:
            mode="automatic" if manual is None else "assisted"
            row=dict(photo=name,side=side,state="unchanged",source=mode,parser=parser)
            rows.append(row)
            try:
                if optimize:
                    base=jaw_edit.draft(frame,ctx,dict(side=side,parser=parser))
                    decision,winner,prior=jaw_optimize.search(frame,labels,ctx,base,base,manual=manual,detail=detail)
                    row["optimization"]=decision
                    check(winner is not None,decision["trials"][0].get("reason","无可靠候选"))
                    _,_,after,grid,report=winner
                    del winner
                    if prior is not None:
                        Image.fromarray(prior).save(out/(name+"-"+side+"-"+mode+"-prior.png"))
                else:
                    after,grid,report=jaw_auto.preview(frame,labels,ctx,side,manual=manual,detail=detail)
            except ValueError as exc:
                row["reason"]=str(exc)
            else:
                if side=="right" and name in ref.FIXED:
                    sub=out/(name+"-"+mode)
                    sub.mkdir()
                    try:
                        row["reference"]=ref.inspect(sub,name,sha,frame,after)
                        row["coverage"]=ref.coverage(row["reference"]["texture_px"])
                    except ValueError as exc:
                        row.update(state="failed_audit",reason=str(exc))
                        print(name,side,mode,"failed audit",exc,flush=True)
                        del after
                        continue
                row.update(report)
                Image.fromarray(grid).save(out/(name+"-"+side+"-"+mode+".png"))
                del after
            print(name,side,row.get("reason",row.get("median_px")),flush=True)
        del frame
    (out/"summary.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--parser",choices=("frozen","zoom6","face19"),default="frozen")
    parser.add_argument("--optimize",action="store_true")
    args=parser.parse_args()
    run(args.out,parser=args.parser,optimize=args.optimize)
