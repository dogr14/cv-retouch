"""Generate the M6.4.2 offline human review sheet from a job evaluation."""
import argparse
from html import escape
import json
from pathlib import Path
from urllib.parse import quote


GROUP = {"baseline": "基准组", "holdout": "留出组"}
CHANGE = {"gain": "新增候选", "loss": "转为跳过", "retained": "保留候选",
          "excluded": "持续跳过", "new": "新样本"}


def select(name, title, choices, blank="未标注"):
    options = "".join(f'<option value="{escape(k)}">{escape(v)}</option>'
                      for k, v in choices.items())
    return (f'<label>{title}<select name="{name}"><option value="">{blank}</option>'
            f'{options}</select></label>')


def card(row):
    folder = row["round"]
    if folder in ("", ".", "..") or "/" in folder or "\\" in folder:
        raise ValueError("Invalid round path")
    root = quote(folder, safe="") + "/result/"
    group, change, state = row["group"], row["change"], row["state"]
    candidate = state == "candidate"
    image = root + ("review.png" if candidate else "preview.png")
    yield (f'<article data-group="{escape(group)}" data-change="{escape(change)}" '
           f'data-round="{escape(folder)}" data-hash="{escape(row["input_sha256"])}" '
           f'data-state="{"candidate" if candidate else "skip"}">')
    yield f'<small>{GROUP[group]} · {CHANGE[change]} · {escape(folder)}</small>'
    yield f'<h2>{escape(row["source"])}</h2>'
    yield f'<p>{escape(row["previous"] or "无旧记录")} → {escape(state)}</p>'
    yield f'<a href="{image}" target="_blank"><img loading="lazy" src="{image}" alt="预览"></a>'
    if candidate:
        yield f'<p>原图 · 权重 · 候选　<a href="{root}portrait.png" target="_blank">原尺寸候选 ↗</a></p>'
    yield '<details><summary>查看诊断记录</summary><pre>'
    yield escape(json.dumps(row["report"], indent=2, ensure_ascii=False))
    yield '</pre></details><div>'
    yield select("visibility", "面部可见度", {"clear": "清晰可见", "partial": "部分可见",
                                          "none": "不可见", "uncertain": "无法判断"})
    yield select("occlusion", "遮挡", {"none": "无遮挡", "hair": "发丝", "mask": "面具或头盔",
                                   "other": "其他遮挡", "uncertain": "无法判断"})
    decision = ({"safe": "蒙版合理", "unsafe": "疑似误修"} if candidate else
                {"correct_skip": "合理跳过", "false_reject": "疑似误拒"})
    yield select("decision", "处理判断", {**decision, "uncertain": "无法判断"})
    if candidate:
        yield select("aesthetic", "审美评价", {"natural": "自然", "weak": "过轻", "strong": "过重",
                                            "artifact": "有瑕疵", "uncertain": "无法判断"})
    yield '</div><label>备注<textarea name="note" rows="2" placeholder="部位、原因或待复核项"></textarea></label></article>'


SCRIPT = """
const cards = [...document.querySelectorAll('article')];
const filters = [...document.querySelectorAll('nav select')];
const fields = card => [...card.querySelectorAll('select,textarea')];
const complete = card => [...card.querySelectorAll('select')].every(s => s.value);
function refresh() {
  let count = 0;
  for (const card of cards) {
    const data = {...card.dataset, progress:complete(card) ? 'done' : 'pending'};
    card.hidden = filters.some(f => f.value && f.value !== data[f.name]);
    if (!card.hidden) count++;
  }
  document.querySelector('output').textContent =
    '显示 ' + count + ' 张 · 已完成 ' + cards.filter(complete).length + '/' + cards.length;
}
document.addEventListener('change', refresh);
refresh();
document.querySelector('#save').onclick = () => {
  const labels = cards.map(c => ({
    round:c.dataset.round, input_sha256:c.dataset.hash, group:c.dataset.group,
    ...Object.fromEntries(fields(c).map(f => [f.name, f.value || null]))
  }));
  const data = JSON.stringify({version:'M6.4.2', labels}, null, 2);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([data], {type:'application/json'}));
  a.download = 'm642-human-labels.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};
document.querySelector('#load').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    if (data.version !== 'M6.4.2' || data.labels.length !== cards.length) throw Error();
    const byRound = new Map(data.labels.map(r => [r.round, r]));
    const edits = [];
    for (const c of cards) {
      const row = byRound.get(c.dataset.round);
      if (!row || row.input_sha256 !== c.dataset.hash || row.group !== c.dataset.group) throw Error();
      for (const f of fields(c)) {
        const value = row[f.name] === null ? '' : row[f.name];
        if (typeof value !== 'string' || (f.options && ![...f.options].some(o => o.value === value))) throw Error();
        edits.push([f, value]);
      }
    }
    if (edits.some(([f]) => f.value) && !confirm('用导入文件替换当前标注？')) return;
    for (const [f, value] of edits) f.value = value;
    refresh();
  } catch { alert('导入失败，请核对版本、照片和标注字段。当前内容已保留。'); }
  finally { event.target.value = ''; }
};
"""


def page(rows):
    yield """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>M6.4.2 人工复核</title><style>
    body{max-width:1080px;margin:auto;padding:1rem;background:#11181d;color:#ebf1f3;font:16px/1.6 system-ui}
    article,nav{margin:1.3rem 0;padding:1.25rem;background:#1a242c;border-radius:14px}
    nav,div{display:flex;gap:1rem;flex-wrap:wrap;align-items:center}
    select,button,textarea,input{font:inherit;background:#253540;color:inherit;border:1px solid #63818c;
    padding:.35rem;border-radius:6px;max-width:100%;box-sizing:border-box}
    textarea{display:block;width:100%}select{display:block}small,a,summary,output{color:#83e4ca}
    img{max-width:100%;max-height:65vh}details,div{margin:1rem 0}pre{white-space:pre-wrap}
    pre,h2{overflow-wrap:anywhere}button,summary{cursor:pointer}h2,p{margin:.25rem 0}
    </style><body><h1>M6.4.2 人工复核</h1>
    <p>请依据画面判断遮挡。未检测到人脸时，不要直接标为遮挡。审美评价仅用于候选。</p>
    <p>标注只保留在本页。关闭前请导出全部标注，之后可重新导入。导出不会提交成片。</p>
    <form autocomplete="off"><nav>"""
    yield select("group", "样本", GROUP, "全部")
    yield select("change", "变化", CHANGE, "全部")
    yield select("state", "结果", {"candidate": "候选", "skip": "跳过"}, "全部")
    yield select("progress", "进度", {"pending": "待完成", "done": "已完成"}, "全部")
    yield """<output></output><button type="button" id="save">导出标注 JSON</button>
    <label>导入标注 <input type="file" id="load" accept=".json"></label></nav>"""
    for row in rows:
        yield from card(row)
    yield "</form><script>" + SCRIPT + "</script></body></html>"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    work = parser.parse_args().job / "work"
    rows = json.loads((work / "evaluation.json").read_text("utf8"))["rows"]
    (work / "labels.html").write_text("\n".join(page(rows)), "utf8")
