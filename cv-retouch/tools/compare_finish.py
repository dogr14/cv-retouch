"""Create a private finish-strength comparison from verified M6.8 candidates."""
import argparse
from html import escape
import json
from pathlib import Path

import numpy as np
from PIL import Image

import changzhao as sdk
from changzhao.portrait.audit import read, require
from changzhao.portrait.compare import match
from changzhao.portrait.pipeline import previous_samples, prior_record, run


def candidate(job, original, expected, worker):
    work, samples, index = previous_samples(job)
    require(len(samples) == 1 and index["worker"] == worker, "Unexpected run")
    match(original, samples[0])
    ticket, report = prior_record(work, index, 1)
    require(ticket["recipe"] == expected and not ticket["approval"]
            and not ticket["inspect_neck"] and report["state"] == "candidate",
            "Expected one verified candidate without manual changes")
    result = work / index["rows"][0]["folder"] / "result"
    return result / "portrait.png", report


def compare(job, row):
    work, samples, index = previous_samples(job)
    require(index and index["version"] == "M6.8" and 1 <= row <= len(samples), "Expected M6.8 row")
    ticket, original = prior_record(work, index, row)
    recipe = ticket["recipe"]
    require(original["state"] == "candidate" and recipe["steps"]["finish"] == "strong"
            and not ticket["approval"] and not ticket["inspect_neck"], "Expected unmodified strong finish")
    sample = samples[row-1]
    balanced = dict(recipe, steps=dict(recipe["steps"], finish="balanced"))
    first, a = candidate(run(replay=job, row=row), sample, recipe, index["worker"])
    require(a == original, "Saved report changed")
    second, b = candidate(run(previous=job, row=row, recipe=balanced), sample, balanced, index["worker"])
    require(a["patch"] == b["patch"] and a["trace"][:5] == b["trace"][:5],
            "Earlier stages changed")
    with Image.open(first) as left, Image.open(second) as right:
        require(left.size == right.size and left.mode == right.mode, "Different native images")
        delta = np.asarray(left, dtype=np.int16) - np.asarray(right, dtype=np.int16)
    ref = read(work / "protection" / f"{row:03}" / "report.json")
    return dict(row=row, subject=sample["subject"], strong=str(first), balanced=str(second),
                roi=ref["roi_xyxy"], turn=ref["quarter_turn"], changed=int(delta.any(axis=2).sum()),
                maximum=int(np.abs(delta).max()), source_hash=sample["input_sha256"],
                protection_hash=sample["sha256"], replay_hash=a["pixel_hash"], balanced_hash=b["pixel_hash"])


def panel(pair):
    cards = []
    for key, label in (("strong", "加强"), ("balanced", "均衡")):
        url = escape(Path(pair[key]).as_uri(), quote=True)
        cards.append(f'<figure><figcaption>{label}　<a href="{url}" target="_blank" rel="noopener">'
                     f'打开原尺寸</a></figcaption><canvas aria-label="{label}面部区域"></canvas>'
                     f'<img hidden src="{url}" alt="{label}"></figure>')
    return (f'<section data-roi="{json.dumps(pair["roi"])}" data-turn="{pair["turn"]}">'
            f'<h2>{pair["row"]:03}　人物 {pair["subject"]}</h2>'
            f'<p>{pair["changed"]:,} 个像素不同，单通道最大差值 {pair["maximum"]} / 255</p>'
            f'<div>{"".join(cards)}</div></section>')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--rows", type=int, nargs="+", required=True)
    args = parser.parse_args()
    pairs = [compare(args.project, row) for row in dict.fromkeys(args.rows)]
    dest = sdk.project.create("M70-finish-compare") / "work"
    template = Path(__file__).with_name("finish_review.html").read_text("utf8")
    (dest / "comparison.json").write_text(json.dumps(pairs, indent=2), "utf8")
    (dest / "index.html").write_text(template.replace("<!--pairs-->", "".join(map(panel, pairs))), "utf8")
    print(dest / "index.html")
