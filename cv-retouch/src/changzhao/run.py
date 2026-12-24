"""Launch a standalone job round. No fallback to ordinary write permissions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from . import project


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def execute(job, name, script, source, args, expected=None):
    if os.name != "nt":
        raise RuntimeError("The restricted runner requires Windows")
    source = Path(source).resolve(strict=True)
    script = Path(script).resolve(strict=True)
    if script.suffix.lower() != ".py" or not source.is_file():
        raise ValueError("expected a Python script and an existing input file")
    record = dict(format="changzhao-round/1", source=str(source), args=args,
                  input_sha256=digest(source), script_sha256=digest(script))
    if expected is not None and record != expected:
        raise ValueError("script, source or invocation differs from the saved round")
    folder = project.step(job, name)
    print(folder, flush=True)
    task = folder / "task.py"
    with task.open("xb") as f:
        f.write(script.read_bytes())
    if digest(task) != record["script_sha256"]:
        raise ValueError("script changed while copying")
    with (folder / "round.json").open("x", encoding="utf8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    result = folder / "result"
    # Assign the label at creation. Never relabel an existing path.
    import win32file
    import win32security
    attrs = win32security.SECURITY_ATTRIBUTES()
    attrs.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "S:(ML;OICI;NW;;;LW)", 1)
    win32file.CreateDirectory(str(result), attrs)
    env = dict(os.environ, TEMP=str(result), TMP=str(result))
    child = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-m",
                            "changzhao._worker", str(task), str(source), *args],
                           cwd=result, env=env)
    if child.returncode:
        raise SystemExit(child.returncode)
    if digest(source) != record["input_sha256"]:
        raise ValueError("source changed during execution")
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("name")
    parser.add_argument("--replay", type=Path, help="existing round in this job")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--script", type=Path)
    parser.add_argument("--args", nargs=argparse.REMAINDER, default=[])
    opt = parser.parse_args()
    job = project.open(opt.job)
    if opt.replay:
        old = opt.replay.resolve(strict=True)
        if old.parent != job / "work" or opt.input or opt.script or opt.args:
            parser.error("replay requires only an existing round of this job")
        record = json.loads((old / "round.json").read_text(encoding="utf8"))
        execute(job, opt.name, old / "task.py", record["source"], record["args"], record)
    else:
        if not opt.input or not opt.script:
            parser.error("provide --input and --script, or --replay")
        execute(job, opt.name, opt.script, opt.input, opt.args)


if __name__ == "__main__":
    main()
