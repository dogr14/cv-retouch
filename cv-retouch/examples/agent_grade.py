"""Generate compact contact sheets. Use --export NAME only for a selected full PNG."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import changzhao as cz


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo")
    parser.add_argument("--gpu", help="Optional GPU name for a soft skin guard")
    parser.add_argument("--filters", action="store_true", help="Compare the bundled 3D LUTs")
    parser.add_argument("--export", metavar="NAME", help="Export one recipe from this sheet")
    parser.add_argument("--strength", type=float, default=1)
    parser.add_argument("--high-precision", action="store_true")
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0,
                        help="Rotate analysis and sheet counterclockwise. Keep export orientation.")
    args = parser.parse_args()
    recipes = cz.filters() if args.filters else cz.looks()
    if args.export is not None and args.export not in recipes:
        parser.error("--export must be one of " + ", ".join(recipes))
    original = cz.load(args.photo, high_precision=args.high_precision)
    turns = args.rotate // 90
    guard = None
    if args.gpu:
        proxy = np.rot90(cz.preview(original), turns).copy()
        prob, labels, _ = cz.segment(proxy, gpu=args.gpu, scores=True)
        skin = prob[:, :, labels.index("face_skin")] + prob[:, :, labels.index("body_skin")]
        soft = cz.mask(np.clip(skin, 0, 1) * .65, feather=1.2)
        guard = cz.mask(np.rot90(soft, -turns), like=original)
    notes = {"strength": args.strength, "skin_guard": args.gpu, "recipes": recipes,
             "preview_rotation": args.rotate, "results": {}}
    frames = {"Original": np.rot90(cz.preview(original, size=640), turns)}
    for name, params in recipes.items():
        # Partial protection would leave patches of skin in color on a monochrome print.
        protect = None if name == "argent" else guard
        image, stats = cz.grade(original, protect=protect, strength=args.strength, **params, report=True)
        label = name.title()
        if args.filters:
            stats["skin_guard_applied"] = protect is not None
            label += f"   {params['lut_strength'] * args.strength:.0%}"
        frames[label] = np.rot90(cz.preview(image, size=640), turns)
        notes["results"][name] = stats
        print(name, stats, flush=True)
        if args.export == name:
            cz.save(image, name + ".png")
        del image

    w, h = frames["Original"].shape[1::-1]
    gap, caption = 12, 42
    cols = (3 if args.filters else 4) if h > w else 2
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (gap+cols*(w+gap), gap+rows*(h+caption)), "#f2f1ec")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=17)
    for i, (name, frame) in enumerate(frames.items()):
        x = gap+(w+gap)*(i % cols)
        y = gap+(h+caption)*(i // cols)
        photo = Image.fromarray(frame)
        sheet.paste(photo, (x, y), photo.getchannel("A") if photo.mode == "RGBA" else None)
        draw.text((x, y+h+8), name, fill="#263039", font=font)
    with Path("grades.jpg").open("xb") as f:
        sheet.save(f, format="JPEG", quality=95, subsampling=0)
    with Path("grades.json").open("x", encoding="utf8") as f:
        json.dump(notes, f, indent=2)


if __name__ == "__main__":
    main()
