import json
import sqlite3
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"/"scripts"))
import agent_links as links


def stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@contextmanager
def scratch():
    path = Path(tempfile.gettempdir())/("agent-links-"+uuid4().hex)
    path.mkdir()
    try:
        yield path
    finally:
        import shutil
        shutil.rmtree(path, ignore_errors=True)


def append(path, record):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


class ActivityTests(unittest.TestCase):
    def test_codex_and_deepseek_lifecycle(self):
        with scratch() as folder:
            for app in ("codex", "deepseek"):
                path = Path(folder)/app
                for busy in (True, False):
                    if app == "codex":
                        event = "task_started" if busy else "task_complete"
                        data = ('{"timestamp":"'+stamp()+'","ordinal":4,"type":"event_msg","payload":{"type":"'+event+'"}}\n').encode()
                    else:
                        event = "turn/start" if busy else "turn/end"
                        data = zstandard.ZstdCompressor().compress(('{"type":"'+event+'","seq":3,"time":'+str(int(time.time()*1000))+'}\n').encode())
                    with path.open("ab") as stream:
                        stream.write(data)
                    for _ in range(2):
                        self.assertIs(links.session(path, app)[0], busy)

    def test_claude_code_lifecycle(self):
        with scratch() as folder:
            path = Path(folder)/"session.jsonl"
            append(path, dict(type="user", timestamp=stamp(), message=dict(role="user", content="fix it")))
            self.assertIs(links.session(path, "claude")[0], True)
            append(path, dict(type="assistant", timestamp=stamp(), message=dict(role="assistant", content=[], stop_reason="tool_use")))
            self.assertIs(links.session(path, "claude")[0], True)
            append(path, dict(type="assistant", timestamp=stamp(), message=dict(role="assistant", content=[], stop_reason="end_turn")))
            self.assertIs(links.session(path, "claude")[0], False)
            append(path, dict(type="user", timestamp=stamp(), isMeta=True, message=dict(role="user", content="meta")))
            self.assertIs(links.session(path, "claude")[0], False)
            append(path, dict(type="system", subtype="turn_duration", timestamp=stamp()))
            self.assertIs(links.session(path, "claude")[0], False)

    def test_pi_lifecycle(self):
        with scratch() as folder:
            path = Path(folder)/"session.jsonl"
            append(path, dict(type="session", id="s", timestamp=stamp(), cwd="/repo"))
            append(path, dict(type="message", timestamp=stamp(), message=dict(role="user", content="hi")))
            self.assertIs(links.session(path, "pi")[0], True)
            append(path, dict(type="message", timestamp=stamp(), message=dict(role="assistant", content=[], stopReason="toolUse")))
            self.assertIs(links.session(path, "pi")[0], True)
            append(path, dict(type="message", timestamp=stamp(), message=dict(role="toolResult", content=[])))
            self.assertIs(links.session(path, "pi")[0], True)
            append(path, dict(type="message", timestamp=stamp(), message=dict(role="assistant", content=[], stopReason="stop")))
            self.assertIs(links.session(path, "pi")[0], False)

    def test_gemini_cli_lifecycle(self):
        with scratch() as folder:
            path = Path(folder)/"session-1.jsonl"
            append(path, dict(sessionId="s", lastUpdated=stamp(), kind="main"))
            append(path, dict(type="user", timestamp=stamp(), content=[dict(text="hi")]))
            self.assertIs(links.session(path, "gemini")[0], True)
            append(path, dict(type="gemini", timestamp=stamp(), content="", toolCalls=[dict(status="running")]))
            self.assertIs(links.session(path, "gemini")[0], True)
            append(path, dict(type="gemini", timestamp=stamp(), content="done", toolCalls=[]))
            self.assertIs(links.session(path, "gemini")[0], False)

    def test_codebuddy_and_workbuddy_lifecycle(self):
        with scratch() as folder:
            path = Path(folder)/"session.jsonl"
            append(path, dict(type="message", role="user", content=[dict(type="input_text", text="hi")]))
            self.assertIs(links.session(path, "codebuddy")[0], True)
            append(path, dict(type="function_call", callId="call_1", name="Bash", arguments="{}"))
            self.assertIs(links.session(path, "codebuddy")[0], True)
            append(path, dict(type="message", role="assistant", status="completed", content=[]))
            self.assertIs(links.session(path, "codebuddy")[0], False)
            append(path, dict(type="message", role="user", providerData=dict(skipRun=True), content=[]))
            self.assertIs(links.session(path, "codebuddy")[0], False)
            append(path, dict(type="message", role="user", content=[dict(type="input_text", text="next")]))
            self.assertIs(links.session(path, "codebuddy")[0], True)

    def test_opencode_sqlite_activity(self):
        with scratch() as folder:
            db = Path(folder)/"opencode.db"
            now = int(time.time()*1000)
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE session(id TEXT PRIMARY KEY, time_updated INTEGER)")
            conn.execute("CREATE TABLE message(id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
            for index in range(5):
                conn.execute("INSERT INTO session VALUES (?, ?)", (f"s{index}", now))
            cases = [
                dict(role="user"),
                dict(role="assistant", time=dict(created=now)),
                dict(role="assistant", time=dict(created=now, completed=now), finish="stop"),
                dict(role="assistant", time=dict(created=now), finish="tool-calls"),
            ]
            for index, data in enumerate(cases):
                conn.execute(
                    "INSERT INTO message VALUES (?, ?, ?, ?)",
                    (f"m{index}", f"s{index}", now, json.dumps(data)),
                )
            conn.commit()
            conn.close()
            count, unknown = links.opencode_activity(db, time.time()-60)
            self.assertEqual(count, 3)
            self.assertTrue(unknown)


class RegistryTests(unittest.TestCase):
    def test_popular_agents_are_registered(self):
        for key in (
            "codex", "deepseek", "claude", "opencode", "pi", "gemini", "workbuddy",
            "codebuddy", "doubao-work", "cursor", "copilot", "qwen", "kimi", "cline", "qoder",
        ):
            self.assertIn(key, links.APPS)
        self.assertEqual(links.APPS["doubao-work"]["name"], "豆包工作")

    def test_referenced_icons_exist_and_parse(self):
        web = Path(__file__).resolve().parents[1]/"src"/"web"/"review"
        for key, spec in links.APPS.items():
            name = spec.get("icon")
            if not name:
                continue
            path = web/name
            self.assertTrue(path.is_file(), f"{key}: missing {name}")
            ET.parse(path)

    def test_workbuddy_children_are_not_codebuddy(self):
        now = time.time()
        processes = {
            1: dict(name="workbuddy.exe", cmdline="", ppid=0, created=now),
            2: dict(name="node.exe", cmdline="node cli/bin/codebuddy --serve", ppid=1, created=now),
        }
        found = links.running_apps(processes)
        self.assertEqual(found.get("workbuddy"), [1])
        self.assertNotIn("codebuddy", found)

    def test_process_only_agent_is_unknown(self):
        processes = {
            7: dict(name="doubaowork.exe", cmdline="", ppid=0, created=time.time()),
        }
        rows = links.check_apps(processes)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "doubao-work")
        self.assertEqual(rows[0]["count"], 0)
        self.assertIs(rows[0]["unknown"], True)


if __name__ == "__main__":
    unittest.main()
