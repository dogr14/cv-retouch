"""Measure the isolated Python test process. Publish reports only after success."""
import json
from pathlib import Path
import runpy
from tempfile import mkdtemp

from coverage import Coverage


def main():
    root = Path("local/checks/coverage")
    root.mkdir(parents=True, exist_ok=True)
    output = Path(mkdtemp(prefix="run-", dir=root))
    measurement = Coverage(
        source=["src/changzhao", "src/scripts"],
        branch=True,
        config_file=False,
        data_file=str(output / ".coverage"),
    )
    measurement.start()
    try:
        runpy.run_path(str(Path(__file__).with_name("run_suite.py")), run_name="__main__")
    finally:
        measurement.stop()
    measurement.save()
    report = output / "coverage.json"
    measurement.json_report(outfile=str(report))
    measurement.html_report(directory=str(output / "html"))
    counts = json.loads(report.read_bytes())["totals"]
    for metric, total in (("lines", "num_statements"), ("branches", "num_branches")):
        hits = counts[f"covered_{metric}"]
        size = counts[total]
        if not size:
            raise SystemExit(f"Missing coverage data for {metric}")
        print(f"[Coverage] {metric} {hits}/{size} ({hits / size:.2%})")
    print(f"[Coverage] {output.relative_to(Path.cwd()) if output.is_absolute() else output}")


if __name__ == "__main__":
    main()
