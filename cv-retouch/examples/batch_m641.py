"""Reprocess unique completed M6.4 inputs in a new restricted job."""
import argparse
import json
from pathlib import Path

import changzhao as cz
from changzhao.run import digest, execute


def read(path):
    return json.loads(path.read_text("utf8"))


def batch(baseline):
    inputs = {}
    for manifest in sorted((baseline / "work").glob("*/round.json")):
        report = manifest.parent / "result/report.json"
        if not report.exists():
            continue
        record = read(manifest)
        inputs.setdefault(record["input_sha256"], (Path(record["source"]), read(report)["state"]))
    if len(inputs) != 32:
        raise ValueError("Expected 32 unique completed baseline inputs")
    # Freeze helper sources into the task itself: replay requires no local imports.
    root = Path(__file__).parent
    code = "\n\n".join((root / name).read_text("utf8") for name in
                       ("pose_m641.py", "mask_m641.py", "orientation_m641.py", "stability_m641.py"))
    compile(code, "trial.py", "exec")
    job = cz.project.create("M641-stability")
    task = job / "work/trial.py"
    with task.open("x", encoding="utf8") as f:
        f.write(code)
    candidate = None
    for key, (path, previous) in sorted(inputs.items(), key=lambda item: item[1][1] == "candidate"):
        if digest(path) != key:
            raise ValueError(f"Input changed: {path}")
        folder = execute(job, path.stem, task, path, [])
        state = read(folder / "result/report.json")["state"]
        print(path.name, previous, "->", state, flush=True)
        if state == "candidate" and candidate is None:
            candidate = folder
    if candidate is None:
        raise RuntimeError("No candidate to replay")
    record = read(candidate / "round.json")
    execute(job, "replay", candidate / "task.py", record["source"], [], record)
    return job


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    print(batch(cz.project.open(parser.parse_args().baseline)))
