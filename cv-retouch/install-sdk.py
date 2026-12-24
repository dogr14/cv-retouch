"""Register this checkout in its existing local virtual environment, without downloads."""
from pathlib import Path
import sys
import sysconfig

root = Path(__file__).resolve().parent
if Path(sys.prefix).resolve() != (root / "local/env/.venv").resolve():
    raise SystemExit("Use local/env/.venv/Scripts/python.exe")
target = Path(sysconfig.get_path("purelib")) / "changzhao-local.pth"
line = str(root / "src") + "\n"
if target.exists():
    if target.read_text() != line:
        raise SystemExit(f"Conflicting registration: {target}")
else:
    with target.open("x") as stream:
        stream.write(line)
print(target)
