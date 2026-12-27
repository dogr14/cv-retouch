"""Fit a local reference or evaluate against a controlled, same-image test grade."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import changzhao as cz


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def skin_mask(photo, turns, gpu):
    proxy = np.rot90(cz.preview(photo), turns).copy()
    scores, names, _ = cz.segment(proxy, gpu=gpu, scores=True)
    prob = scores[:, :, names.index("face_skin")] + scores[:, :, names.index("body_skin")]
    # Fully lock high-confidence skin, soften the transition around its edges.
    guard = cz.mask(np.clip(prob, 0, 1), feather=1)
    guard = np.clip((guard-.2)/.6, 0, 1)
    return cz.mask(np.rot90(guard, -turns), like=photo)


def sheet(frames):
    previews = [Image.fromarray(frame) for _, frame in frames]
    w = max(f.width for f in previews)
    h = max(f.height for f in previews)
    gap = 14
    board = Image.new("RGB", (gap + 3*(w+gap), h+62), "#f2f1ec")
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default(size=17)
    for i, ((label, _), image) in enumerate(zip(frames, previews)):
        x = gap + i*(w+gap)
        board.paste(image, (x+(w-image.width)//2, gap+(h-image.height)//2),
                    image.getchannel("A") if image.mode == "RGBA" else None)
        draw.text((x, h+gap+11), label, font=font, fill="#263039")
    with Path("match.jpg").open("xb") as f:
        board.save(f, format="JPEG", quality=95, subsampling=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reference", type=Path, help="Absolute path to the reference photo")
    mode.add_argument("--demo", action="store_true", help="Use source with a known test grade")
    parser.add_argument("--reference-sha256", help="Require this digest of the reference file")
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0)
    parser.add_argument("--gpu", help="Optional GPU name for source skin protection")
    parser.add_argument("--no-filters", action="store_true")
    parser.add_argument("--high-precision", action="store_true")
    parser.add_argument("--export", action="store_true", help="Also write the full PNG")
    args = parser.parse_args()
    if args.demo and args.reference_sha256:
        parser.error("--reference-sha256 needs --reference")
    turns = args.rotate // 90
    source = cz.load(args.photo, high_precision=args.high_precision)
    notes = dict(source_sha256=digest(args.photo), rotation=args.rotate,
                 use_filters=not args.no_filters, gpu=args.gpu, high_precision=args.high_precision)
    if args.demo:
        known = dict(cz.filters()["sodium"], lut_strength=.85, steps=[
            dict(op="curves", points=[[0, 0], [64, 75], [128, 137], [192, 196], [255, 255]])])
        reference = cz.grade(source, **known)
        notes["test_reference"] = known
    else:
        sha = digest(args.reference)
        if args.reference_sha256 and sha != args.reference_sha256:
            raise ValueError("Reference SHA-256 mismatch")
        reference = cz.load(args.reference, high_precision=args.high_precision)
        if digest(args.reference) != sha:
            raise ValueError("Reference changed during loading")
        notes.update(reference=str(args.reference.resolve()), reference_sha256=sha)

    guard = skin_mask(source, turns, args.gpu) if args.gpu else None
    if guard is not None:
        guard = np.rint(guard*255).astype(np.uint8)
        with Path("protect.png").open("xb") as f:
            Image.fromarray(guard).save(f, format="PNG")
    # The demo reference is aligned. Never carry a source mask onto another photo.
    ref_weights = 255-guard if args.demo and guard is not None else None
    recipe, fit = cz.match(source, reference, protect=guard, reference_weights=ref_weights,
                           use_filters=not args.no_filters, report=True)
    with Path("recipe.json").open("x", encoding="utf8") as f:
        json.dump(recipe, f, indent=2, allow_nan=False)
    candidate, stats = cz.grade(source, protect=guard, report=True, **recipe)
    saved = json.loads(Path("recipe.json").read_text(encoding="utf8"))
    saved_guard = None
    if guard is not None:
        with Image.open("protect.png") as im:
            saved_guard = np.array(im)
        locked = guard == 255
        notes["locked"] = int(locked.sum())
        notes["changed_locked"] = int(np.count_nonzero(np.any(
            source[locked] != candidate[locked], axis=1)))
        if notes["changed_locked"]:
            raise ValueError("Protected pixels changed")
    if not np.array_equal(candidate, cz.grade(source, protect=saved_guard, **saved)):
        raise ValueError("Full-resolution recipe replay differs")
    notes.update(fit=fit, grade=stats, replay_identical=True,
                 output_sha256=hashlib.sha256(candidate).hexdigest())
    if args.demo:
        # Aligned source and test reference allow a separate whole-image error check.
        notes["rgb_mae_before"] = float(np.mean(cv2.absdiff(source, reference)[:, :, :3]))
        notes["rgb_mae_after"] = float(np.mean(cv2.absdiff(candidate, reference)[:, :, :3]))

    def view(image, rotation):
        return np.rot90(cz.preview(image, size=540), rotation)

    sheet([("Original", view(source, turns)),
           ("Test reference  /  same photo" if args.demo else "Reference",
            view(reference, turns if args.demo else 0)),
           ("Match  /  " + recipe.get("lut", "adjustments").title(), view(candidate, turns))])
    if args.export:
        cz.save(candidate, "match.png")
    with Path("match.json").open("x", encoding="utf8") as f:
        json.dump(notes, f, indent=2, ensure_ascii=False, allow_nan=False)
    print(json.dumps(dict(recipe=recipe, before=fit["distance_before"],
                          after=fit["distance_after"], warnings=fit["warnings"],
                          replay_identical=True), ensure_ascii=False))


if __name__ == "__main__":
    main()
