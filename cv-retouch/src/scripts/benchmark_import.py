"""Time the workbench import processing stages in an isolated temporary project."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from review_web import Desk, read


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--runs",type=int,choices=range(1,11),default=2)
    args=parser.parse_args()
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        desk=Desk(root/"project")
        for index in range(args.runs):
            with TemporaryDirectory(dir=root) as run:
                folder=Path(run)
                start=perf_counter()
                desk.process(args.input.resolve(),folder)
                elapsed=perf_counter()-start
                base=read(folder/"base/report.json")
                detail=read(folder/"detail/report.json")
                gpu={k:{field:v[field] for field in ("adapter","session_reused","init_ms","run_ms")}
                     for k,v in base["inference"].items() if isinstance(v,dict) and "provider" in v}
                print(json.dumps(dict(run=index+1,seconds=round(elapsed,3),gpu=gpu,
                                      base=base["performance"],detail=detail["performance"],
                                      guards_failed=base["guards_failed"]+detail["guards_failed"])),
                      flush=True)


if __name__=="__main__":
    main()
