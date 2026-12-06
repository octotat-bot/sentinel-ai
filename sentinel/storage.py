"""Local SQLite session snapshots; single backend process only."""
import json
import sqlite3
from pathlib import Path
from contextlib import closing


class SessionStore:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL
            )""")

    def connect(self):
        db=sqlite3.connect(self.path,timeout=5)
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def load(self):
        with closing(self.connect()) as db:
            return [(sid,created,json.loads(payload)) for sid,created,payload in
                    db.execute("SELECT id,created_at,payload FROM sessions ORDER BY created_at,id")]

    def save(self,sid,created_at,payload):
        data=json.dumps(payload,allow_nan=False,separators=(",",":"))
        with closing(self.connect()) as db, db:
            db.execute("""INSERT INTO sessions(id,created_at,payload) VALUES(?,?,?)
                       ON CONFLICT(id) DO UPDATE SET payload=excluded.payload""",
                       (sid,created_at,data))

    def delete(self,sid):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE id=?",(sid,))
