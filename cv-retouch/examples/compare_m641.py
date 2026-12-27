"""Compare two audited trial jobs by source digest and build an offline labeling sheet."""
import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path
from urllib.parse import quote


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def collect(work):
    unique, missing, repeats = {}, [], []
    for manifest in sorted(work.glob("*/round.json")):
        folder = manifest.parent
        record = read(manifest)
        path = folder / "result/report.json"
        if not path.is_file():
            missing.append(folder.name)
            continue
        report = read(path)
        digest = record["input_sha256"]
        if digest in unique:
            old = unique[digest]
            if any(old["report"].get(k) != report.get(k) for k in ("state", "pixel_hash")):
                raise ValueError(f"Conflicting outcomes for {digest}")
            repeats.append(folder.name)
            continue
        unique[digest] = dict(source=Path(record["source"]).name,
                              round=folder.name, report=report)
    return unique, missing, repeats


def compare(baseline, work):
    old, missed, repeats = collect(baseline)
    new, missing, replays = collect(work)
    audit = read(work / "audit.json")
    checked = {r["round"]: r for r in audit["rows"]}
    if not old or old.keys() != new.keys():
        raise ValueError(f"Different or empty input sets: {len(old)} vs {len(new)}, "
                         f"{len(old.keys() ^ new.keys())} unmatched")
    rows = []
    for digest, item in new.items():
        before = old[digest]["report"]["state"]
        after = item["report"]["state"]
        change = { (False, True): "gain", (True, False): "loss",
                   (True, True): "retained", (False, False): "excluded" }[
                       before == "candidate", after == "candidate"]
        check = checked.get(item["round"], {})
        ok = bool(check.get("ok") and check.get("state") == after and
                  check.get("pixel_hash") == item["report"].get("pixel_hash"))
        rows.append(dict(input_sha256=digest, baseline_state=before, state=after,
                         change=change, audit_ok=ok, **item))
    return dict(unique=len(rows), baseline_missing=missed, baseline_repeats=repeats,
                missing=missing, replays=replays, replay_verified=audit["replay_verified"],
                ok=bool(audit["ok"] and not missing and all(r["audit_ok"] for r in rows)),
                counts=dict(Counter(r["change"] for r in rows)), rows=rows)


LABELS = {"gain": "新增候选", "loss": "转为跳过", "retained": "保留候选", "excluded": "持续跳过"}


def page(data, work):
    yield """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>M6.4.1 跨图对照</title>
    <style>
    body{background:#13191e;color:#e1ebef;font:16px/1.65 system-ui;
         max-width:1080px;margin:auto;padding:1rem}
    article{border-top:1px solid #51606b;padding:1rem 0 2rem}
    nav{position:sticky;top:0;background:#1b2831;padding:.6rem}
    button,select,input{font:inherit;color:inherit;background:#23353e;
         border:1px solid #617783;border-radius:.35rem;padding:.3rem;margin:.25rem}
    img{display:block;max-width:100%;max-height:65vh;margin:.8rem 0}
    pre{white-space:pre-wrap;overflow-wrap:anywhere}
    a,button,summary{color:#9eead6;cursor:pointer}strong{color:#ffc080}
    </style><h1>M6.4 → M6.4.1 跨图对照</h1>
    <p>按原片摘要去重。优先检查新增候选的发丝、眼妆与唇线。像素校验不代表人工认可。
    标注仅保留在当前页面，关闭前请导出。导出不会提交成片。</p>"""
    yield f'<p>共 {data["unique"]} 张 · 基线缺报告 {len(data["baseline_missing"])} 轮 · 新版验收 ' + (
        '通过</p>' if data["ok"] else '<strong>未通过</strong></p>')
    yield '<nav><button id="download">导出标注 JSON</button> <span id="count"></span> '
    for key, label in LABELS.items():
        count = data["counts"].get(key, 0)
        if count:
            yield f'<a href="#{key}">{label} {count}</a> '
    yield '</nav>'
    for key, label in LABELS.items():
        if not data["counts"].get(key):
            continue
        yield f'<h2 id="{key}" style="scroll-margin-top:6rem">{label}</h2>'
        for row in data["rows"]:
            if row["change"] != key:
                continue
            report = row["report"]
            state = row["state"]
            folder = row["round"]
            path = quote(folder) + "/result/"
            yield (f'<article data-hash="{escape(row["input_sha256"])}" data-round="{escape(folder)}">'
                   f'<b>{escape(row["source"])}</b> · {escape(row["baseline_state"])} → {escape(state)}')
            if not row["audit_ok"]:
                yield '<strong> 验收异常</strong>'
            image = "review.png" if state == "candidate" else "preview.png"
            if (work / folder / "result" / image).is_file():
                yield f'<a href="{path}{image}"><img loading="lazy" src="{path}{image}" alt="审片预览"></a>'
            else:
                yield "<p>没有预览图</p>"
            if state == "candidate":
                yield (f'<a href="{path}portrait.png">原尺寸候选</a> · '
                       f'<a href="{path}allowed.png">允许区域</a> · '
                       f'改动 {report["changed"]:,} 像素 · 最大通道差 {report["max_delta"]}')
            details = escape(json.dumps(report, ensure_ascii=False, indent=2))
            yield f'<details><summary>过滤面积与诊断</summary><pre>{details}</pre></details>'
            options = (("safe", "蒙版合理"), ("unsafe", "疑似误修")) if state == "candidate" else (
                ("correct_skip", "合理跳过"), ("false_reject", "疑似误拒"))
            yield '<label>人工判断 <select><option value="">未标注</option>'
            for value, text in (*options, ("uncertain", "无法判断")):
                yield f'<option value="{value}">{text}</option>'
            yield '</select></label><label>备注 <input placeholder="部位与原因"></label></article>'
    yield """<script>
    const cards = Array.from(document.querySelectorAll('article'));
    function labels() {
      return cards.map(c => ({input_sha256:c.dataset.hash, round:c.dataset.round,
        label:c.querySelector('select').value || null, note:c.querySelector('input').value}));
    }
    function count() {
      document.getElementById('count').textContent = '已标注 ' +
        labels().filter(r => r.label).length + '/' + cards.length + ' · ';
    }
    document.addEventListener('change', count);
    count();
    document.getElementById('download').onclick = () => {
      const blob = new Blob([JSON.stringify({version:'M6.4.1', labels:labels()}, null, 2)],
        {type:'application/json'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'm641-human-labels.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    };
    </script></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baselinejob", type=Path)
    parser.add_argument("newjob", type=Path)
    args = parser.parse_args()
    baseline, work = (job.resolve() / "work" for job in (args.baselinejob, args.newjob))
    if baseline.samefile(work):
        parser.error("Choose a separate new job")
    data = compare(baseline, work)
    html = "\n".join(page(data, work))
    (work / "comparison.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    (work / "compare.html").write_text(html, "utf8")
    print({k: v for k, v in data.items() if k != "rows"})
    return 0 if data["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
