"""Small same-workspace transport for CLI clients without loopback access."""
from contextlib import closing
import json
import sqlite3
import time

TTL=120


def initialize(db):
    with closing(sqlite3.connect(db)) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS handoffs(
            task TEXT PRIMARY KEY, updated REAL, summary TEXT, command TEXT, reply TEXT)""")
        con.execute("DELETE FROM handoffs WHERE updated<?",(time.time()-TTL,))
        con.commit()


def publish(db,summary):
    with closing(sqlite3.connect(db)) as con:
        con.execute("""INSERT INTO handoffs(task,updated,summary) VALUES(?,?,?)
            ON CONFLICT(task) DO UPDATE SET updated=excluded.updated,summary=excluded.summary""",
                    (summary["task"],time.time(),json.dumps(summary)))
        con.commit()


def drop(db,key):
    with closing(sqlite3.connect(db)) as con:
        con.execute("DELETE FROM handoffs WHERE task=?",(key,))
        con.commit()


def active(db):
    if not db.is_file():
        return []
    with closing(sqlite3.connect(db)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='handoffs'").fetchone():
            return []
        return [json.loads(row[0]) for row in con.execute(
            "SELECT summary FROM handoffs WHERE updated>=?",(time.time()-TTL,))]


def submit(db,key,data,timeout=60):
    if not db.is_file():
        raise ValueError("未找到工作台数据库")
    raw=json.dumps(data)
    if len(raw)>8192:
        raise ValueError("指令过长")
    with closing(sqlite3.connect(db)) as con:
        with con:
            result=con.execute("""UPDATE handoffs SET command=?,reply=NULL
                WHERE task=? AND updated>=? AND command IS NULL
                AND (reply IS NULL OR json_extract(reply,'$.expires')<?)""",
                (raw,key,time.time()-TTL,time.time()))
            if not result.rowcount:
                raise ValueError("任务不存在、已过期或另有请求正在处理，请重新查询 active")
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            time.sleep(.2)
            row=con.execute("SELECT reply FROM handoffs WHERE task=?",(key,)).fetchone()
            if row is None:
                raise ValueError("交接已关闭")
            if row[0]:
                with con:
                    con.execute("UPDATE handoffs SET reply=NULL WHERE task=? AND reply=?",(key,row[0]))
                reply=json.loads(row[0])["result"]
                if "error" in reply:
                    raise ValueError(reply["error"])
                return reply
        with con:
            con.execute("UPDATE handoffs SET command=NULL WHERE task=? AND command=?",(key,raw))
        raise ValueError("未及时收到回执，请核对网页及 active 的版本后再操作")


def receive(db,key,preview):
    with closing(sqlite3.connect(db)) as con:
        row=con.execute("SELECT command FROM handoffs WHERE task=?",(key,)).fetchone()
        if not row or not row[0]:
            return
        try:
            result=preview(json.loads(row[0]))
        except (ValueError,KeyError,TypeError,RuntimeError,OSError) as exc:
            result=dict(error=str(exc))
        with con:
            con.execute("UPDATE handoffs SET command=NULL,reply=? WHERE task=? AND command=?",
                        (json.dumps(dict(expires=time.time()+10,result=result)),key,row[0]))
