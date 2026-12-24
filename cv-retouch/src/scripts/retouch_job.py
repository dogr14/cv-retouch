"""Group standalone retouch runs without touching the review desk's catalog."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil

from project_paths import PROJECTS


def label(value):
    value = value.strip()
    if (not value or len(value) > 48 or value.endswith(".")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)):
        raise ValueError("Use a name of 1–48 characters, without path separators or trailing dots")
    return value


def create(name):
    name = label(name)
    now = datetime.now()
    base = f"{now:%Y%m%d}-{name}"
    PROJECTS.mkdir(parents=True, exist_ok=True)
    if PROJECTS.resolve() != PROJECTS.parent.resolve() / PROJECTS.name:
        raise ValueError("Unexpected projects link")
    for n in range(1, 10000):
        folder = PROJECTS / (base if n == 1 else f"{base}-{n:02}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        (folder / "work").mkdir()
        (folder / "final").mkdir()
        meta = dict(format="cv-retouch-job/1", name=name, created=now.isoformat(timespec="seconds"))
        (folder / "project.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return folder
    raise FileExistsError(base)


def project(folder):
    folder = Path(folder).resolve(strict=True)
    marker = folder / "project.json"
    if (PROJECTS.resolve() != PROJECTS.parent.resolve() / PROJECTS.name
            or folder.parent != PROJECTS.resolve() or marker.resolve() != marker
            or json.loads(marker.read_text(encoding="utf-8")).get("format") != "cv-retouch-job/1"):
        raise ValueError("Expected a retouch job under local/projects")
    for child in ("work", "final"):
        path = folder / child
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Unexpected link: {path}")
    return folder


def add_destination(parser):
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--out", type=Path)
    dest.add_argument("--job", type=Path, help="Append a new run to a retouch_job project")


def step(folder, name):
    name = label(name)
    work = project(folder) / "work"
    work.mkdir(exist_ok=True)
    numbers = [int(m[1]) for item in work.iterdir()
               if (m := re.match(r"^([0-9]+)-", item.name))]
    number = max(numbers, default=0) + 1
    path = work / f"{number:03}-{name}"
    path.mkdir()
    return path


def keep(folder, source, name=None):
    folder = project(folder)
    source = Path(source).resolve(strict=True)
    if not source.is_file() or not source.is_relative_to(folder / "work"):
        raise ValueError("Select a file in this project's work folder")
    final = folder / "final"
    final.mkdir(exist_ok=True)
    target = final / (source.name if name is None else label(name) + source.suffix)
    if target.is_symlink() or target.resolve() != target:
        raise ValueError("Unexpected output link")
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    new = commands.add_parser("new")
    new.add_argument("name", nargs="?")
    new.add_argument("--open", action="store_true")
    add = commands.add_parser("step")
    add.add_argument("folder", type=Path)
    add.add_argument("name")
    save = commands.add_parser("keep")
    save.add_argument("folder", type=Path)
    save.add_argument("source", type=Path)
    save.add_argument("--name", help="New base name, without extension")
    args = parser.parse_args()
    try:
        if args.action == "new":
            result = create(args.name if args.name is not None else input("工程名（如 DSC_2692-厚涂）："))
            if args.open:
                os.startfile(result)
        elif args.action == "step":
            result = step(args.folder, args.name)
        else:
            result = keep(args.folder, args.source, args.name)
        print(result)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
