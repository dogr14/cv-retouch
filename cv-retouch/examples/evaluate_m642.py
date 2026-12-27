"""Compare audited M6.4.1 and M6.4.2 jobs with a predeclared holdout."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def collect(work):
    audit = read(work / "audit.json")
    require(audit["ok"] and audit["replay_verified"], f"Audit failed in {work}")
    verified = {row["round"]: row for row in audit["rows"]}
    manifests = sorted(work.glob("*/round.json"))
    require(len(manifests) == len(verified) == len(audit["rows"]), "Incomplete audit")
    workers, inputs, replays = set(), {}, []
    for manifest in manifests:
        folder = manifest.parent
        record = read(manifest)
        report = read(folder / "result/report.json")
        check = verified[folder.name]
        source = Path(record["source"])
        digest = record["input_sha256"]
        state = report["state"]
        require(check["ok"] and check["state"] == state and check["source"] == source.name,
                f"Stale audit for {folder}")
        if state == "candidate":
            for field in ("pixel_hash", "max_delta", "changed"):
                require(check[field] == report[field], f"Stale {field} for {folder}")
        else:
            require(state.startswith("skip_"), f"Unknown state in {folder}")
        worker = hashlib.sha256((folder / "task.py").read_bytes()).hexdigest()
        require(record["script_sha256"] == worker, f"Worker changed in {folder}")
        workers.add(worker)
        with source.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                    f"Input changed for {folder}")
        previous = inputs.get(digest)
        if previous:
            require(check.get("repeat_of") == previous["round"]
                    and state == previous["state"]
                    and report.get("pixel_hash") == previous["report"].get("pixel_hash"),
                    f"Inconsistent replay for {folder}")
            if state == "candidate":
                replays.append(folder.name)
            continue
        require("repeat_of" not in check, f"Unexpected replay in {folder}")
        inputs[digest] = dict(round=folder.name, source=source.name, state=state,
                              input_sha256=digest, report=report)
    require(replays and len(workers) == 1, f"Missing candidate replay or mixed workers in {work}")
    return inputs, workers.pop(), replays


def evaluate(baseline, work):
    cohort = read(work / "cohort.json")
    groups = {item["input_sha256"]: item["group"] for item in cohort}
    require(len(groups) == len(cohort) and
            Counter(groups.values()) == {"baseline": 32, "holdout": 12},
            "Expected two disjoint groups of 32 and 12 distinct inputs")
    old, _, _ = collect(baseline)
    new, worker, replays = collect(work)
    require({k for k, v in groups.items() if v == "baseline"} == set(old),
            "Baseline input set changed")
    require(groups.keys() == new.keys(), "Trial does not match cohort")
    rows, mismatches = [], []
    for entry in cohort:
        key = entry["input_sha256"]
        row = new[key]
        require(row["source"] == entry["source"], f"Unexpected source for {key}")
        previous = old[key]["state"] if key in old else None
        change = "new"
        if previous is not None:
            change = {(True, True): "retained", (True, False): "loss",
                      (False, True): "gain", (False, False): "excluded"}[
                          previous == "candidate", row["state"] == "candidate"]
            if change == "retained" and old[key]["report"]["pixel_hash"] != row["report"]["pixel_hash"]:
                mismatches.append(row["source"])
        rows.append(dict(**row, previous=previous, change=change, group=groups[key]))

    changes = Counter(row["change"] for row in rows if row["group"] == "baseline")
    summary = dict(ok=not mismatches and not changes["loss"], script_sha256=worker,
                   replays=replays, replay_verified=True, pixel_mismatches=mismatches,
                   changes=dict(changes))
    for group in ("baseline", "holdout"):
        states = Counter(row["state"] for row in rows if row["group"] == group)
        summary[group] = dict(total=sum(states.values()), candidates=states["candidate"],
                              states=dict(states))
    return dict(ok=summary["ok"], summary=summary, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baselinejob", type=Path)
    parser.add_argument("newjob", type=Path)
    args = parser.parse_args()
    baseline = args.baselinejob.resolve() / "work"
    work = args.newjob.resolve() / "work"
    require(not baseline.samefile(work), "Expected separate jobs")
    data = evaluate(baseline, work)
    (work / "evaluation.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    print(json.dumps(data["summary"], ensure_ascii=False, indent=2))
    return 0 if data["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
