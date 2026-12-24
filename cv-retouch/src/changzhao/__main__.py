"""Maintenance commands for the local checkout."""
import argparse
import json
from .maintenance import GROUPS, cleanup


def main():
    parser = argparse.ArgumentParser(prog="python -m changzhao")
    sub = parser.add_subparsers(required=True)
    cmd = sub.add_parser("cleanup", help="Preview local usage and disposable caches")
    cmd.add_argument("--groups", nargs="+", choices=GROUPS)
    cmd.add_argument("--confirm", metavar="TOKEN", help="Permanently delete the exact previewed caches")
    cmd.add_argument("--details", action="store_true", help="Include every selected path")
    cmd.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        r = cleanup(args.groups, confirm=args.confirm, details=args.details)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return int(bool(r["errors"]))
    print("只读预览" if r["dry_run"] else "清理结果（容量为执行前统计）", r["root"])
    for name, row in r["directories"].items():
        print(f"{name:14} {row['bytes']/2**20:9.1f} MiB  {row['files']:6}  {row['keep']}")
    print(f"合计 {r['total_files']} 个文件，{r['total_bytes']/2**30:.2f} GiB")
    for item in r["repeated_rounds"]:
        print(f"仅供复核，参数相同 {item['bytes']/2**20:.1f} MiB  {item['path']}")
    print("可清理缓存")
    for name, row in r["groups"].items():
        print(f"{name:14} {row['bytes']/2**20:9.1f} MiB  {row['files']:6}")
    for name in r.get("candidates", []):
        print(name)
    print(f"候选 {r['candidate_files']} 个文件，{r['candidate_bytes']/2**20:.1f} MiB，跳过 {len(r['skipped'])} 项")
    if r["dry_run"] and r["token"]:
        print("关闭相关进程后，如确定永久删除，请用相同范围追加 --confirm", r["token"])
    if not r["dry_run"]:
        print(f"已删除 {r['removed_files']} 个文件，{r['removed_bytes']/2**20:.1f} MiB")
    for error in r["errors"]:
        print("错误", error)
    return int(bool(r["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
