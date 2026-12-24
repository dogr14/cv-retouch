"""M5.0b Agent client. Read masks, compare two candidates or replay a frozen one."""
import argparse
import base64
from functools import partial
import json
from pathlib import Path
import re
import tempfile
import time

import numpy as np
from PIL import Image

from agent_api import compile_skin_exposure, PARTS
from local_agent import call
from project_paths import PROCESSED
import workspaces


def read_mask(send, photo, revision, selection=None):
    query = dict(id=photo, revision=revision, action="inspect")
    if selection is not None:
        query["selection"] = selection
    res = send("agent-masks", query)
    raw = base64.b64decode(res.pop("weights"), validate=True)
    return res, np.frombuffer(raw, np.uint8).reshape(1024, 1024)


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


def render(send, frozen, exposure, folder, replay=False):
    binding = frozen["binding"]
    photo = binding["id"]
    current, _ = read_mask(send, photo, binding["revision"])
    if current["origin"] != frozen["origin"] or current["binding"] != binding:
        raise ValueError("stale_base")
    plan = compile_skin_exposure(frozen["origin"], frozen["masks"], exposure)
    job = dict(action="submit", id=photo, revision=binding["revision"], plan=plan,
               name=f"Agent skin {exposure:+d}")
    if replay:
        job.update(mode="from", cell="step-1")
    status = send("runs", job)
    path = f'runs/{photo}/{status["run"]}'
    deadline = time.monotonic() + 600
    while status["state"] in ("queued", "running", "stopping"):
        if time.monotonic() >= deadline:
            raise TimeoutError(path)
        time.sleep(.25)
        status = send(path)
    if status["state"] != "completed":
        raise ValueError(status.get("error") or status["state"])
    if status["origin"] != frozen["origin"]:
        raise ValueError("stale_base")
    outputs = send(path+"/review")["outputs"]
    report = json.loads(outputs[0]["data"]["text/plain"])
    metrics = report["metrics"]
    if not metrics["passed"] or metrics["protected_changed"] or metrics["outside_changed"]:
        raise ValueError("review checks failed")
    folder.mkdir()
    for output in outputs[1:]:
        data = output["data"]
        name = data["text/plain"]
        if name in ("before.jpg", "after.jpg", "before-crop.png", "after-crop.png"):
            (folder/name).write_bytes(base64.b64decode(data.get("image/png") or data["image/jpeg"], validate=True))
    current, _ = read_mask(send, photo, binding["revision"])
    if current["origin"] != frozen["origin"]:
        raise ValueError("stale_base")
    result = dict(exposure=exposure, run=status["run"], origin=status["origin"],
                  plan=plan, metrics=metrics, box=report["box"])
    save_json(folder/"review.json", result)
    return result


def compare(send, photo, revision, folder, assist, replace, values):
    if len(values) != 2 or any(type(v) is not int or not -50 <= v <= 50 for v in values) or values[0] == values[1]:
        raise ValueError("expected two distinct exposures in [-50,50]")
    frozen = send("agent-masks", dict(action="freeze", id=photo, revision=revision,
                                      assist=assist, replace=replace))
    save_json(folder/"frozen.json", frozen)
    grids = {}
    for part, ref in frozen["masks"].items():
        meta, grid = read_mask(send, photo, revision, ref["selection"])
        if meta["origin"] != frozen["origin"]:
            raise ValueError("stale_base")
        Image.fromarray(grid).save(folder/(part+".png"))
        grids[part] = grid
    meta, protection = read_mask(send, photo, revision)
    if meta["origin"] != frozen["origin"]:
        raise ValueError("stale_base")
    Image.fromarray(protection).save(folder/"protection.png")
    blocked = np.maximum.reduce([protection, grids["eyes"], grids["lips"], grids["hair"]]) > 0
    effective = np.where(blocked, 0, grids["face_skin"]).astype(np.uint8)
    Image.fromarray(effective).save(folder/"effective.png")
    reviews = [render(send, frozen, v, folder/label) for label, v in zip(("A","B"), values)]
    if reviews[0]["metrics"]["baseline_sha256"] != reviews[1]["metrics"]["baseline_sha256"]:
        raise ValueError("baseline mismatch")
    with Image.open(folder/"A"/"before.jpg") as src:
        overlay = src.convert("RGB")
        for mask, color in ((effective, "#22de91"), (blocked.astype(np.uint8)*255, "#ff425e")):
            alpha = Image.fromarray(mask//2).resize(src.size, Image.Resampling.NEAREST)
            overlay.paste(color, (0, 0, *src.size), alpha)
        overlay.save(folder/"overlay.png")
    outcome = "review" if any(r["metrics"]["changed"] for r in reviews) else "unchanged"
    return dict(state=outcome, candidates=reviews)


def commit(send, photo, revision, candidate):
    review = json.loads((candidate/"review.json").read_text(encoding="utf8"))
    return send("agent-skin/commit", dict(id=photo, revision=revision, run=review["run"],
                origin=review["origin"], pixel_sha256=review["metrics"]["pixel_sha256"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=workspaces.DEFAULT)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--id", required=True)
    parser.add_argument("--revision", type=int)
    parser.add_argument("--out", type=Path, default=PROCESSED/"agent-skin")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--selection")
    mode.add_argument("--protection", action="store_true")
    mode.add_argument("--compare", nargs=2, type=int, metavar=("A","B"))
    mode.add_argument("--replay", type=Path, help="A or B directory in a previous comparison")
    mode.add_argument("--commit", type=Path, help="save a reviewed candidate as a new local layer")
    mode.add_argument("--edit-exposure", type=int, nargs=2, metavar=("INDEX","VALUE"),
                      help="edit an existing Agent skin layer by zero-based index")
    for name in ("assist", "replace"):
        parser.add_argument("--"+name, nargs=2, action="append", default=[], metavar=("PART","ID"))
    args = parser.parse_args()
    if not re.fullmatch("[a-f0-9]{24}", args.id):
        parser.error("invalid photo ID")
    send = partial(call, args.port, project=args.project)
    photo = args.id
    if args.edit_exposure:
        if args.revision is None or args.assist or args.replace:
            parser.error("editing requires --revision and no mask overrides")
        index, value = args.edit_exposure
        updated = send("pipeline", dict(id=photo, revision=args.revision, action="edit_skin_exposure",
                                        index=index, exposure=value))
        print(json.dumps(dict(revision=updated["revision"], layer=updated["layers"][index]),ensure_ascii=False))
        return
    if args.commit:
        if args.revision is None or args.assist or args.replace:
            parser.error("commit requires the candidate's original --revision and no mask overrides")
        print(json.dumps(commit(send, photo, args.revision, args.commit), ensure_ascii=False))
        return
    view = send("pipeline/"+photo)
    if not view or args.revision is not None and args.revision != view["revision"]:
        parser.error("open the photo first or refresh the revision")
    revision = view["revision"]
    if args.assist or args.replace:
        if not args.compare:
            parser.error("manual inputs require --compare")
        parts = [k for k,v in args.assist+args.replace]
        if len(parts) != len(set(parts)) or set(parts)-PARTS.keys():
            parser.error("assign each part at most once")
    if args.list:
        result = dict(revision=revision, protection=view["mask"], layers=view["layers"],
                      selections=send("selections/"+photo))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.compare and (args.revision is None or len(set(args.compare)) != 2
                         or any(not -50 <= v <= 50 for v in args.compare)):
        parser.error("supply --revision and two different integers in [-50,50]")
    args.out.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=args.out))
    if args.compare:
        result = compare(send, photo, revision, folder, dict(args.assist), dict(args.replace), args.compare)
    elif args.replay:
        frozen = json.loads((args.replay.parent/"frozen.json").read_text(encoding="utf8"))
        old = json.loads((args.replay/"review.json").read_text(encoding="utf8"))
        current, _ = read_mask(send, photo, revision)
        if current["binding"] != frozen["binding"] or current["origin"] != frozen["origin"]:
            parser.error("stale_base")
        new = render(send, frozen, old["exposure"], folder/"replay", replay=True)
        equal = new["metrics"]["pixel_sha256"] == old["metrics"]["pixel_sha256"]
        result = dict(state="verified" if equal else "mismatch", run=new["run"])
    else:
        result, grid = read_mask(send, photo, revision, args.selection)
        Image.fromarray(grid).save(folder/"mask.png")
        result.update(nonzero=int(np.count_nonzero(grid)), soft=int(((grid>0)&(grid<255)).sum()))
    save_json(folder/"result.json", result)
    print(json.dumps(dict(folder=str(folder.resolve()), state=result.get("state","saved"))))
    if result.get("state") == "mismatch":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
