"""Internal isolated-mode worker. Drop integrity before reading any task code."""
from pathlib import Path
import runpy
import sys

import win32api
import win32con
import win32file
import win32security as security
import pywintypes


def require_denied(path, access):
    # OPEN_EXISTING requests a handle only. Never write, truncate or create a probe.
    try:
        handle = win32file.CreateFile(str(path), access, 7, None, win32con.OPEN_EXISTING,
                                      win32con.FILE_FLAG_BACKUP_SEMANTICS, None)
    except pywintypes.error as exc:
        if exc.winerror != 5:
            raise
    else:
        handle.Close()
        raise PermissionError(f"Refusing to run with write access to {path}")


def main():
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise RuntimeError("Use python -m changzhao.run")
    low = "S-1-16-4096"
    token = security.OpenProcessToken(win32api.GetCurrentProcess(),
                                      win32con.TOKEN_QUERY | win32con.TOKEN_ADJUST_DEFAULT)
    security.SetTokenInformation(token, security.TokenIntegrityLevel,
                                 (security.ConvertStringSidToSid(low), 0x20))
    sid, _ = security.GetTokenInformation(token, security.TokenIntegrityLevel)
    token.Close()
    if security.ConvertSidToStringSid(sid) != low:
        raise PermissionError("Expected low integrity")
    task, source = map(Path, sys.argv[1:3])
    src = Path(__file__).resolve().parents[1]
    # FILE_WRITE_DATA and FILE_ADD_FILE share bit 2.
    for path in (src, src / "scripts", src / "scripts/retouch_core.py", Path(__file__),
                 task, source, task.parent.parent.parent / "final"):
        require_denied(path, 2)
    print("Low integrity verified. Engine, input, task and final write probes denied.", flush=True)
    sys.argv = sys.argv[1:]
    runpy.run_path(str(task), run_name="__main__")


if __name__ == "__main__":
    main()
