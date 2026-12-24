"""Count local agent sessions across popular coding and work agents.

File-backed agents are read incrementally. A session is active when its latest
lifecycle record says so. SQLite-backed agents use the same read-only access
pattern. Some desktop agents only expose a process, so they are reported as
running with an unknown activity state instead of a guessed count.
"""
from datetime import datetime
from pathlib import Path
import json
import os
import re
import sqlite3
from threading import Lock
from time import monotonic, time

import psutil
import zstandard

WINDOW = 900
START_SLACK = 5
MAX_AGE = 86400
EVENT = re.compile(rb'^\{"timestamp":"([^"]+)".{0,48}?"type":"event_msg","payload":\{"type":"(task_started|task_complete|turn_aborted|turn_completed)"')
FRAME = b"\x28\xb5\x2f\xfd"
_cache = {}
_lock = Lock()
_last = float("-inf")
_rows = []


def _number_time(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str) and value.strip().lstrip("+-").isdigit():
        number = float(value)
    else:
        return None
    if not number:
        return None
    return number / 1000 if abs(number) > 100_000_000_000 else number


def _iso_time(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _stamp(value):
    result = _number_time(value)
    return result if result is not None else _iso_time(value)


def _seen(state, value):
    stamp = _stamp(value)
    if stamp is not None and stamp > state.get("seen", 0):
        state["seen"] = stamp


def _object(line):
    if line.startswith(b"\xef\xbb\xbf"):
        line = line[3:]
    try:
        obj = json.loads(line)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def _parse_codex(line, state):
    match = EVENT.match(line[:180])
    if match:
        state["active"] = match[2] == b"task_started"
    if line.startswith(b'{"timestamp":"'):
        end = line.find(b'"', 14)
        if end > 14:
            _seen(state, line[14:end].decode("utf-8", "replace"))


def _parse_deepseek(line, state):
    match = re.match(rb'^\{"type":"([^"]+)".{0,48}?"time":(\d+)', line[:140])
    if match:
        _seen(state, int(match[2]) / 1000)
        if match[1] in (b"turn/start", b"turn/end", b"turn/abort"):
            state["active"] = match[1] == b"turn/start"


def _parse_claude(line, state):
    obj = _object(line)
    if not obj:
        return
    _seen(state, obj.get("timestamp"))
    kind = obj.get("type")
    if kind == "user":
        if obj.get("isMeta"):
            return
        state["active"] = True
    elif kind == "assistant":
        message = obj.get("message")
        if not isinstance(message, dict):
            return
        reason = message.get("stop_reason")
        if reason in ("end_turn", "stop_sequence", "max_tokens", "refusal"):
            state["active"] = False
        elif reason in ("tool_use", "pause_turn"):
            state["active"] = True
        elif reason is not None:
            state["active"] = None
    elif kind == "system":
        if obj.get("subtype") in ("turn_duration", "stop_hook_summary"):
            state["active"] = False
    elif kind == "result":
        state["active"] = False


def _parse_pi(line, state):
    obj = _object(line)
    if not obj:
        return
    _seen(state, obj.get("timestamp"))
    if obj.get("type") != "message":
        return
    message = obj.get("message")
    if not isinstance(message, dict):
        return
    role = message.get("role")
    if role == "user":
        state["active"] = True
    elif role == "toolResult":
        state["active"] = True
    elif role == "assistant":
        reason = message.get("stopReason")
        if reason in ("toolUse", "deferred", "pending"):
            state["active"] = True
        elif reason in ("stop", "length", "error", "aborted"):
            state["active"] = False
        else:
            state["active"] = None


def _parse_gemini(line, state):
    obj = _object(line)
    if not obj:
        return
    if "$set" in obj:
        change = obj.get("$set")
        if isinstance(change, dict):
            _seen(state, change.get("lastUpdated"))
        return
    _seen(state, obj.get("timestamp") or obj.get("lastUpdated"))
    kind = obj.get("type")
    if kind == "user":
        state["active"] = True
    elif kind in ("gemini", "assistant"):
        tools = obj.get("toolCalls") or []
        pending = any(
            isinstance(tool, dict)
            and tool.get("status") not in ("success", "error", "cancelled", "canceled", "failed")
            for tool in tools
        )
        if pending:
            state["active"] = True
        elif obj.get("content"):
            state["active"] = False
        else:
            state["active"] = True


def _parse_codebuddy(line, state):
    obj = _object(line)
    if not obj:
        return
    _seen(state, obj.get("timestamp"))
    kind = obj.get("type")
    if kind == "message":
        role = obj.get("role")
        provider = obj.get("providerData")
        if role == "user":
            if obj.get("isMeta"):
                return
            if isinstance(provider, dict) and (provider.get("skipRun") or provider.get("agent") == "compact"):
                return
            state["active"] = True
        elif role == "assistant":
            status = obj.get("status")
            if status in ("completed", "failed", "cancelled", "canceled"):
                state["active"] = False
            elif status:
                state["active"] = True
            else:
                state["active"] = None
    elif kind in ("function_call", "function_call_result", "reasoning"):
        state["active"] = True


PARSERS = {
    "codex": _parse_codex,
    "deepseek": _parse_deepseek,
    "claude": _parse_claude,
    "pi": _parse_pi,
    "gemini": _parse_gemini,
    "codebuddy": _parse_codebuddy,
}


def session(path, key):
    stat = path.stat()
    size = stat.st_size
    stamp = (size, stat.st_mtime_ns)
    old, offset, active, seen = _cache.get(path, (None, 0, None, 0))
    if old == stamp:
        return active, seen
    if old and size <= old[0]:
        offset, active, seen = 0, None, 0
    with path.open("rb") as stream:
        stream.seek(offset)
        data = stream.read(size-offset)
    if key == "deepseek":
        boundary = data.rfind(FRAME)
        offset += max(0, boundary)
        data = zstandard.ZstdDecompressor().stream_reader(data, read_across_frames=True).read()
    else:
        offset += data.rfind(b"\n") + 1
    state = {"active": active, "seen": seen or 0}
    parse = PARSERS[key]
    for line in data.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            continue
        parse(line, state)
    if key == "codebuddy":
        state["seen"] = max(state["seen"], stat.st_mtime)
    elif not state["seen"]:
        state["seen"] = stat.st_mtime
    _cache[path] = stamp, offset, state["active"], state["seen"]
    return state["active"], state["seen"]


def _sqlite_uri(path):
    return path.resolve().as_uri() + "?mode=ro"


def opencode_activity(db, start):
    count = 0
    unknown = False
    since = int((max(start, time()-WINDOW)-START_SLACK) * 1000)
    conn = sqlite3.connect(_sqlite_uri(db), uri=True, timeout=0.5)
    try:
        rows = conn.execute(
            "SELECT id, time_updated FROM session WHERE time_updated >= ?", (since,)
        ).fetchall()
        for session_id, updated in rows:
            if not isinstance(updated, (int, float)) or updated < since:
                continue
            row = conn.execute(
                "SELECT data FROM message WHERE session_id = ? ORDER BY time_created DESC LIMIT 1",
                (session_id,),
            ).fetchone()
            if not row or not row[0]:
                unknown = True
                continue
            try:
                data = json.loads(row[0])
            except (TypeError, ValueError):
                unknown = True
                continue
            if not isinstance(data, dict):
                unknown = True
                continue
            role = data.get("role")
            if role == "user":
                count += 1
                continue
            if role != "assistant":
                unknown = True
                continue
            finish = data.get("finish")
            times = data.get("time")
            if finish:
                active = finish in ("tool-calls", "tool_calls", "toolUse", "tool-use")
            else:
                active = not isinstance(times, dict) or times.get("completed") in (None, 0)
            if active:
                count += 1
    finally:
        conn.close()
    return count, unknown


def _codex_roots():
    home = Path(os.environ.get("CODEX_HOME") or (Path.home()/".codex"))
    return [home/"sessions"]


def _claude_roots():
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home()/".claude"))
    return [home/"projects"]


def _pi_roots():
    roots = [Path.home()/".pi"/"agent"/"sessions", Path.home()/".pi"/"sessions"]
    configured = os.environ.get("PI_CODING_AGENT_DIR")
    if configured:
        roots.insert(0, Path(configured)/"sessions")
    return list(dict.fromkeys(roots))


def _gemini_roots():
    return [Path.home()/".gemini"/"tmp"]


def _workbuddy_roots():
    homes = []
    for name in ("WORKBUDDY_CONFIG_DIR", "WORKBUDDY_AI_CONFIG_DIR"):
        value = os.environ.get(name)
        if value:
            homes.append(Path(value))
    homes.extend([Path.home()/".workbuddy", Path.home()/".workbuddy-ai"])
    return [home/"projects" for home in dict.fromkeys(homes)]


def _codebuddy_roots():
    home = Path(os.environ.get("CODEBUDDY_CONFIG_DIR") or (Path.home()/".codebuddy"))
    return [home/"projects"]


def _data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or (Path.home()/".local"/"share"))


def _db_paths(name, variable):
    data = _data_home()/name
    override = os.environ.get(variable)
    if override:
        return [data/override]
    try:
        channels = sorted(data.glob(name+"-*.db"))
    except OSError:
        channels = []
    return [data/(name+".db")] + channels


def _opencode_dbs():
    return _db_paths("opencode", "OPENCODE_DB")


def _kilo_dbs():
    return _db_paths("kilo", "KILO_DB")


APPS = {
    "codex": dict(
        name="Codex", icon="codex-color.svg", mark="CX",
        procs=("codex.exe", "codex"), detect="files",
        roots=_codex_roots, pattern="rollout-*.jsonl", parser="codex",
    ),
    "deepseek": dict(
        name="DeepSeek Harness", icon="deepseek-color.svg", mark="DS",
        procs=("deepseek harness.exe", "deepseek-harness", "deepseek harness"), detect="files",
        roots=lambda: [Path.home()/".dsh"/"sessions"],
        pattern="session.v4.jsonl.zstd", parser="deepseek",
    ),
    "claude": dict(
        name="Claude Code", icon="claudecode-color.svg", mark="CC",
        procs=("claude.exe", "claude"),
        cmdlines=("@anthropic-ai/claude-code", "claude-code/cli.js"),
        detect="files", roots=_claude_roots, pattern="*.jsonl", parser="claude",
        skip_parts=("subagents",),
    ),
    "opencode": dict(
        name="opencode", icon="opencode-color.svg", mark="OC",
        procs=("opencode.exe", "opencode"), detect="sqlite", dbs=_opencode_dbs,
    ),
    "pi": dict(
        name="Pi", icon="pi-color.svg", mark="Pi",
        procs=("pi.exe", "pi"),
        cmdlines=("pi-coding-agent", "@mariozechner/pi", "pi-mono"),
        detect="files", roots=_pi_roots, pattern="*.jsonl", parser="pi",
    ),
    "gemini": dict(
        name="Gemini CLI", icon="geminicli-color.svg", mark="GM",
        procs=("gemini.exe", "gemini"), cmdlines=("@google/gemini-cli",),
        detect="files", roots=_gemini_roots, pattern="session-*.jsonl", parser="gemini",
    ),
    "kilocode": dict(
        name="Kilo Code", icon="kilocode-color.svg", mark="KC",
        procs=("kilo.exe", "kilo"), cmdlines=("kilocode", "kilo-code"),
        detect="sqlite", dbs=_kilo_dbs,
    ),
    "workbuddy": dict(
        name="WorkBuddy", icon="workbuddy-color.svg", mark="WB",
        procs=("workbuddy.exe", "workbuddy-app.exe", "workbuddyai.exe", "workbuddy", "workbuddyai"),
        detect="files", roots=_workbuddy_roots, pattern="*.jsonl", parser="codebuddy",
        skip_parts=("subagents",),
    ),
    "codebuddy": dict(
        name="CodeBuddy", icon="codebuddy-color.svg", mark="CB",
        procs=("codebuddy.exe", "codebuddy"),
        cmdlines=("@tencent-ai/codebuddy-code", "codebuddy-code"),
        detect="files", roots=_codebuddy_roots, pattern="*.jsonl", parser="codebuddy",
        skip_parts=("subagents",), not_under=("workbuddy",),
    ),
    "doubao-work": dict(
        name="豆包工作", icon="doubao-color.svg", mark="豆",
        procs=("doubaowork.exe", "doubao work.exe", "doubao work"), detect="process",
    ),
    "cursor": dict(
        name="Cursor", icon="cursor-color.svg", mark="CU",
        procs=("cursor.exe", "cursor"), detect="process",
    ),
    "copilot": dict(
        name="GitHub Copilot CLI", icon="copilot-color.svg", mark="CP",
        procs=("copilot.exe", "copilot"), cmdlines=("@github/copilot",), detect="process",
    ),
    "qwen": dict(
        name="Qwen Code", icon="qwen-color.svg", mark="QW",
        procs=("qwen.exe", "qwen"), cmdlines=("@qwen-code/qwen-code",), detect="process",
    ),
    "kimi": dict(
        name="Kimi CLI", icon="kimi-color.svg", mark="KM",
        procs=("kimi.exe", "kimi"), cmdlines=("kimi-cli", "@moonshot-ai"), detect="process",
    ),
    "cline": dict(
        name="Cline", icon="cline-color.svg", mark="CL",
        procs=("cline.exe", "cline"), detect="process",
    ),
    "qoder": dict(
        name="Qoder", icon="qoder-color.svg", mark="QD",
        procs=("qoder.exe", "qoder cn.exe", "qoder-cn.exe", "qoder", "qoder cn"),
        detect="process",
    ),
    "antigravity": dict(
        name="Antigravity", icon=None, mark="AG",
        procs=("antigravity.exe", "agy.exe", "antigravity", "agy"), detect="process",
    ),
    "amp": dict(
        name="Amp", icon="amp-color.svg", mark="AM",
        procs=("amp.exe", "amp"), detect="process",
    ),
    "kiro": dict(
        name="Kiro", icon="kiro-color.svg", mark="KR",
        procs=("kiro.exe", "kiro"), detect="process",
    ),
    "trae": dict(
        name="Trae", icon="trae-color.svg", mark="TR",
        procs=("trae.exe", "trae cn.exe", "trae", "trae cn"), detect="process",
    ),
    "windsurf": dict(
        name="Windsurf", icon="windsurf-color.svg", mark="WS",
        procs=("windsurf.exe", "windsurf"), detect="process",
    ),
    "zcode": dict(
        name="ZCode", icon=None, mark="ZC",
        procs=("zcode.exe", "zcode"), detect="process",
    ),
}


def _processes():
    table = {}
    for proc in psutil.process_iter(["pid", "ppid", "name", "cmdline", "create_time"]):
        info = proc.info
        cmdline = info.get("cmdline") or []
        if isinstance(cmdline, str):
            text = cmdline.lower()
        else:
            text = " ".join(str(part) for part in cmdline).lower()
        table[info["pid"]] = dict(
            name=(info.get("name") or "").lower(),
            cmdline=text,
            ppid=info.get("ppid") or 0,
            created=info.get("create_time") or 0,
        )
    return table


def _descends(pid, parents, processes):
    seen = set()
    while pid in processes and pid not in seen:
        seen.add(pid)
        parent = processes[pid].get("ppid")
        if parent in parents:
            return True
        pid = parent
    return False


def running_apps(processes):
    found = {}
    for key, spec in APPS.items():
        names = spec.get("procs", ())
        markers = spec.get("cmdlines", ())
        pids = [
            pid for pid, info in processes.items()
            if info.get("name") in names or any(marker in info.get("cmdline", "") for marker in markers)
        ]
        if pids:
            found[key] = pids
    for key, spec in APPS.items():
        parents = spec.get("not_under")
        if key in found and parents:
            blocked = set()
            for other in parents:
                blocked.update(found.get(other, ()))
            if blocked:
                found[key] = [pid for pid in found[key] if not _descends(pid, blocked, processes)]
                if not found[key]:
                    del found[key]
    return found


def _file_activity(spec, start):
    roots = []
    unknown = False
    for root in spec["roots"]():
        try:
            if root.is_dir():
                roots.append(root)
        except OSError:
            unknown = True
    if not roots:
        return 0, True
    skip = {part.lower() for part in spec.get("skip_parts", ())}
    files = set()
    for root in roots:
        try:
            for path in root.rglob(spec["pattern"]):
                if skip and skip.intersection(part.lower() for part in path.parts):
                    continue
                files.add(path)
        except OSError:
            unknown = True
    count = 0
    now = time()
    for path in files:
        try:
            if path.stat().st_mtime < start-MAX_AGE:
                continue
            active, seen = session(path, spec["parser"])
            if not seen or seen < start-START_SLACK:
                continue
            if active and now-seen < WINDOW:
                count += 1
            elif active is not False:
                unknown = True
        except (OSError, ValueError, KeyError, zstandard.ZstdError, UnicodeError):
            unknown = True
    return count, unknown


def _sqlite_activity(spec, start):
    dbs = []
    for path in spec["dbs"]():
        try:
            if path.is_file():
                dbs.append(path)
        except OSError:
            pass
    if not dbs:
        return 0, True
    count = 0
    unknown = False
    for path in dbs:
        try:
            active, uncertain = opencode_activity(path, start)
        except (sqlite3.Error, OSError, ValueError):
            unknown = True
            continue
        count += active
        unknown = unknown or uncertain
    return count, unknown


def check_apps(processes=None):
    processes = _processes() if processes is None else processes
    rows = []
    now = time()
    for key, pids in running_apps(processes).items():
        spec = APPS[key]
        start = min((processes[pid].get("created") or 0) for pid in pids) or now
        try:
            kind = spec["detect"]
            if kind == "process":
                count, unknown = 0, True
            elif kind == "sqlite":
                count, unknown = _sqlite_activity(spec, start)
            else:
                count, unknown = _file_activity(spec, start)
        except Exception:
            count, unknown = 0, True
        rows.append(dict(
            id=key, name=spec["name"], icon=spec.get("icon"), mark=spec.get("mark"),
            count=count, unknown=bool(unknown),
        ))
    rows.sort(key=lambda row: (-row["count"], row["name"].lower()))
    return rows


def status():
    global _last, _rows
    with _lock:
        if monotonic()-_last >= 1:
            _rows = check_apps()
            _last = monotonic()
        return dict(apps=[dict(row) for row in _rows])
