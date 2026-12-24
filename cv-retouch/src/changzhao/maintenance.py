"""Read-only local inventory and explicit, cache-only maintenance."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from project_paths import LOCAL

GROUPS = ("bytecode", "inference", "edge_cache")
_KEEP = {
    "inputs": "原片", "projects": "试修、脚本、重放依赖及成片",
    "processed": "历史版本、工作台数据库和导出", "models": "精修及壁纸模型",
    "analysis": "分析记录", "env": "运行环境及依赖", "checks": "测试工程和历史证据",
    "cache": "其他或未识别的缓存",
}
_PYC = re.compile(r"(.+)\.cpython-[0-9]+(?:\.opt-[12])?\.pyc")
_INFERENCE = re.compile(r"cache/[a-f0-9]{64}/(?:pose|human|sam|embedding)-[a-f0-9]{64}\.npz")
_EDGE = re.compile(
    r"checks/m15/(edge-(?:test|[0-9]+))/"
    r"(?:(?:ShaderCache|GrShaderCache)|Default/(?:GPUCache|DawnGraphiteCache|DawnWebGPUCache|Cache/Cache_Data))/"
    r"(?:index|data_[0-9]+|f_[a-f0-9]+|[a-f0-9]{16}_[0-9]+)"
)


def _linked(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0)
                                            & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _stamp(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)


def _inspect(root):
    if _linked(root.lstat()) or root.resolve(strict=True) != root:
        raise ValueError("local must be an ordinary directory without path redirection")
    files, skipped, errors = {}, [], []

    def walk(folder):
        try:
            with os.scandir(folder) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            errors.append(str(exc))
            return
        for entry in entries:
            p = Path(entry.path)
            rel = p.relative_to(root).as_posix()
            try:
                st = entry.stat(follow_symlinks=False)
                if _linked(st):
                    skipped.append(rel)
                elif stat.S_ISDIR(st.st_mode):
                    walk(p)
                elif stat.S_ISREG(st.st_mode):
                    files[rel] = st.st_size
                else:
                    skipped.append(rel)
            except OSError as exc:
                errors.append(str(exc))

    walk(root)
    return files, skipped, errors


def _group(rel, files):
    if rel.startswith("cache/") and _INFERENCE.fullmatch(rel):
        return "inference"
    if rel.startswith("env/") and "/__pycache__/" in rel:
        parent, name = rel.rsplit("/__pycache__/", 1)
        m = _PYC.fullmatch(name)
        if (m and parent.split("/")[1] in (".venv", ".venv-download", ".venv-diffusion")
                and parent + "/" + m[1] + ".py" in files):
            return "bytecode"
    if rel.startswith("checks/m15/"):
        m = _EDGE.fullmatch(rel)
        if m and f"checks/m15/{m[1]}/Local State" in files:
            return "edge_cache"
    return None


def _rounds(root, files, errors):
    """Repeated invocation metadata is a review hint, never deletion authority."""
    sources, seen, repeated = set(), {}, []
    for rel in files:
        if not re.fullmatch(r"projects/[^/]+/work/[^/]+/round\.json", rel):
            continue
        folder = rel.rsplit("/", 1)[0]
        try:
            rec = json.loads((root / rel).read_text(encoding="utf8"))
            if not isinstance(rec, dict) or not isinstance(rec.get("source"), str):
                raise ValueError("missing source")
            sources.add(os.path.normcase(os.path.abspath(rec["source"])))
        except (OSError, ValueError) as exc:
            errors.append(f"{rel}: {exc}")
            continue
        if rec.get("format") != "changzhao-round/1":
            continue
        sizes = sum(n for p, n in files.items() if p.startswith(folder + "/result/"))
        if not sizes:
            continue
        key = (folder.rsplit("/", 1)[0], json.dumps(rec, sort_keys=True))
        if key in seen:
            repeated.append(dict(path=folder, earlier=seen[key], bytes=sizes))
        else:
            seen[key] = folder
    return sources, repeated


def _check_file(root, rel):
    path = root / rel
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or _linked(st) or st.st_nlink != 1:
        raise ValueError("not a single ordinary file")
    return _stamp(st)


def _remove(root, rel, expected):
    path = root / rel
    for parent in reversed(path.relative_to(root).parents):
        if _linked((root / parent).lstat()):
            raise ValueError("redirected directory")
    if _check_file(root, rel) != expected:
        raise ValueError("changed after scan")
    path.unlink()


def cleanup(groups=None, *, confirm=None, details=False):
    """Preview local usage and cache candidates. No writes unless confirm is supplied.

    groups: one name or a list from bytecode, inference, edge_cache (default all).
    details=True includes relative file names. To permanently remove a reviewed set,
    call cleanup with the same groups and confirm=preview['token']. Stop all users
    of those caches first. A changed selection requires a new preview. Only caches
    are eligible. Repeated rounds and large directories are for review only.
    """
    if isinstance(groups, str):
        groups = [groups]
    if groups is None:
        groups = GROUPS
    if not isinstance(groups, (list, tuple)) or not groups or any(g not in GROUPS for g in groups):
        raise ValueError(f"Choose one or more of {GROUPS}")
    selected = sorted(set(groups))
    if confirm is not None and (not isinstance(confirm, str) or not confirm):
        raise ValueError("Expected the token from a preview")
    root = LOCAL
    files, skipped, errors = _inspect(root)
    sources, repeated = _rounds(root, files, errors)
    totals, counts, subdirs = Counter(), Counter(), Counter()
    plan = {}
    buckets = {g: dict(files=0, bytes=0) for g in selected}
    for rel, size in files.items():
        top = rel.split("/", 1)[0]
        totals[top] += size
        counts[top] += 1
        if rel.count("/") >= 2:
            subdirs["/".join(rel.split("/", 2)[:2])] += size
        group = _group(rel, files)
        if group not in buckets:
            continue
        if os.path.normcase(str(root / rel)) in sources:
            skipped.append(rel)
            continue
        try:
            stamp = _check_file(root, rel)
        except ValueError:
            skipped.append(rel)
            continue
        except OSError as exc:
            errors.append(str(exc))
            continue
        plan[rel] = stamp
        buckets[group]["files"] += 1
        buckets[group]["bytes"] += stamp[2]

    snapshot = json.dumps(["cleanup/1", str(root), selected, plan], sort_keys=True)
    token = hashlib.sha256(snapshot.encode()).hexdigest() if plan and not errors else None
    report = dict(root=str(root), dry_run=confirm is None, total_bytes=sum(totals.values()),
                  total_files=len(files), groups=buckets, candidate_files=len(plan),
                  candidate_bytes=sum(b["bytes"] for b in buckets.values()), token=token,
                  directories={d: dict(bytes=n, files=counts[d], keep=_KEEP.get(d, "未分类"))
                               for d, n in totals.most_common()},
                  largest=dict(subdirs.most_common(15)), repeated_rounds=repeated,
                  skipped=skipped, errors=errors, removed_files=0, removed_bytes=0)
    if details:
        report["candidates"] = list(plan)
    if confirm is None:
        return report
    if confirm != token:
        raise ValueError("Preview expired, incomplete or different scope. Run cleanup() again.")
    report["token"] = None
    for rel, stamp in plan.items():
        try:
            _remove(root, rel, stamp)
        except (OSError, ValueError) as exc:
            errors.append(f"{rel}: {exc}")
            continue
        report["removed_files"] += 1
        report["removed_bytes"] += stamp[2]
    return report
