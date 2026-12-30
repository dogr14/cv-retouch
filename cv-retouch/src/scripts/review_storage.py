"""SQLite access for workspace votes and style presets. Never share a connection."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3


class ReviewStorage:
    def __init__(self, database: Path):
        self.database = database

    @staticmethod
    def initialize(connection: sqlite3.Connection) -> None:
        # The workspace index still owns the shared style_presets schema.
        connection.execute("CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")

    def events(self) -> list[dict]:
        with closing(sqlite3.connect(self.database)) as con:
            rows = con.execute("SELECT payload FROM events ORDER BY id")
            return [json.loads(payload) for (payload,) in rows]

    def append_event(self, event: dict) -> None:
        with closing(sqlite3.connect(self.database)) as con, con:
            con.execute("INSERT INTO events(payload) VALUES(?)", (json.dumps(event),))

    def presets(self) -> list[dict]:
        with closing(sqlite3.connect(self.database)) as con:
            rows = con.execute("SELECT id,name,params,created FROM style_presets ORDER BY rowid DESC")
            return [dict(id=key, name=name, params=json.loads(params), created=created)
                    for key, name, params, created in rows]

    def add_preset(self, key: str, name: str, params: dict, created: str) -> None:
        with closing(sqlite3.connect(self.database)) as con, con:
            con.execute(
                "INSERT INTO style_presets(id,name,folded,params,created) VALUES(?,?,?,?,?)",
                (key, name, name.casefold(), json.dumps(params), created),
            )
