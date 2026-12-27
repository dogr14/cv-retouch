"""Run with the project interpreter and the path to a fresh M6.4 job."""
import argparse
import hashlib
from html import escape
import json
from pathlib import Path
from urllib.parse import quote

import changzhao as cz
import numpy as np
from PIL import Image


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pixels(source, result):
    # Use the same source color management, but decode the saved pixels directly.
    before = cz.load(source)
    changed = maximum = 0
    digest = hashlib.sha256()
    h, w, channels = before.shape
    with Image.open(result / "portrait.png") as output, Image.open(result / "allowed.png") as mask:
        require(output.size == mask.size == (w, h), "size mismatch")
        require(output.mode == {3: "RGB", 4: "RGBA"}[channels], "channel mismatch")
        require(mask.mode in ("1", "L"), "expected single-channel mask")
        for top in range(0, h, 256):
            bottom = min(h, top + 256)
            box = (0, top, w, bottom)
            a = before[top:bottom]
            b = np.asarray(output.crop(box))
            digest.update(b)
            m = np.asarray(mask.crop(box).convert("L"))
            require(not np.any((m != 0) & (m != 255)), "nonbinary mask")
            require(np.array_equal(a[..., 3:], b[..., 3:]), "alpha changed")
            delta = np.abs(b.astype(np.int16) - a).max(axis=2)
            require(not np.any(delta[m == 0]), "change outside allowed region")
            if channels == 4:
                require(not np.any(delta[a[..., 3] != 255]), "changed translucent pixel")
            require(not np.any((b == 255) & (a != 255)), "new highlight clipping")
            require(not np.any((b == 0) & (a != 0)), "new shadow clipping")
            maximum = max(maximum, int(delta.max()))
            changed += int(np.count_nonzero(delta))
    require(changed and maximum <= 14, "empty or excessive edit")
    return dict(changed=changed, max_delta=maximum, pixel_hash=digest.hexdigest())


def audit(folder, row, seen):
    record = json.loads((folder / "round.json").read_text("utf8"))
    source = Path(record["source"])
    row["source"] = source.name
    for path, key in [(source, "input_sha256"), (folder / "task.py", "script_sha256")]:
        with path.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == record[key],
                    f"{key} mismatch")
    result = folder / "result"
    report = json.loads((result / "report.json").read_text("utf8"))
    state = row["state"] = report["state"]
    if state == "candidate":
        row.update(pixels(source, result))
        for field in ("changed", "max_delta", "pixel_hash"):
            require(row[field] == report[field], f"{field} mismatch")
        with Image.open(result / "review.png") as preview:
            preview.verify()
    else:
        require(state.startswith("skip_") and len(state) > 5, "unknown state")
        require(not (result / "portrait.png").exists(), "skipped round has portrait")
    key = (record["input_sha256"], record["script_sha256"], tuple(record["args"]))
    if key in seen:
        previous = seen[key]
        row["repeat_of"] = previous["round"]
        require((state, row.get("pixel_hash")) ==
                (previous["state"], previous.get("pixel_hash")), "replay mismatch")
    else:
        seen[key] = row
    row["ok"] = True


def page(rows):
    yield """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>M6.4 跨图审片</title><style>
    body{background:#171b1f;color:#eee;font:16px/1.6 system-ui;margin:3vw auto;
    max-width:1080px;padding:1em}img{max-width:100%}article{border-top:1px solid #58626a;
    padding:1em 0}a{color:#80dfc9}strong{color:#ffad95}</style>
    <h1>M6.4 跨图审片</h1><p>像素检查只验证改动范围和强度。请人工检查发丝、五官和肤质。</p>"""
    for row in rows:
        path = quote(row["round"]) + "/result/"
        yield f'<article><b>{escape(row["round"])} · {escape(row.get("source", ""))}</b>'
        if not row["ok"]:
            yield f'<p><strong>验收异常 · {escape(row["error"])}</strong></p>'
        elif row["state"] == "candidate":
            yield (f'<p>改动 {row["changed"]:,} 像素 · 最大通道差 {row["max_delta"]} · '
                   f'<a href="{path}portrait.png">查看原尺寸候选</a></p>'
                   f'<img loading="lazy" src="{path}review.png" alt="原片、蒙版与候选">')
        else:
            yield f'<p>跳过 · {escape(row["state"])}</p>'
        if row["ok"] and "repeat_of" in row:
            yield f'<p>与 {escape(row["repeat_of"])} 复跑结果一致</p>'
        yield "</article>"
    yield "</html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    work = parser.parse_args().job / "work"
    rows, seen = [], {}
    for manifest in sorted(work.glob("*/round.json")):
        row = dict(round=manifest.parent.name, ok=False)
        try:
            audit(manifest.parent, row, seen)
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {error}"
        rows.append(row)
        print(row, flush=True)
    require(rows, "no rounds")
    replay = any(r["ok"] and r["state"] == "candidate" and "repeat_of" in r for r in rows)
    summary = dict(ok=replay and all(r["ok"] for r in rows), replay_verified=replay, rows=rows)
    (work / "audit.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    (work / "review.html").write_text("\n".join(page(rows)), "utf8")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
