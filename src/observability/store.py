"""Independent SQLite records and durable export queue. No execution checkpoints."""
from contextlib import contextmanager
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS traces(trace_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,
 session_id TEXT, previous_run_id TEXT, status TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY, trace_id TEXT NOT NULL,
 parent_id TEXT, kind TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL,
 started_at REAL NOT NULL, ended_at REAL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS export_outbox(id TEXT PRIMARY KEY, attempts INTEGER NOT NULL DEFAULT 0,
 exported_at REAL, last_error TEXT);
"""
class Store:
    def __init__(self, path, *, create=True):
        self.path = Path(path)
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("Telemetry paths must not be symlinks")
        if create:
            with self.connect() as db:
                db.executescript(SCHEMA)
    @contextmanager
    def connect(self):
        # sqlite's own context manager commits but does not close the handle on Windows.
        if self.path.is_symlink():
            raise ValueError("Invalid telemetry database")
        db = sqlite3.connect(self.path, timeout=0.2)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()
    def trace(self, trace_id, run_id, session_id=None, previous_run_id=None):
        import time
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO traces VALUES(?,?,?,?,?,?)",
                       (trace_id, run_id, session_id, previous_run_id, "RUNNING", time.time()))
    def status(self, trace_id, status):
        with self.connect() as db:
            db.execute("UPDATE traces SET status=? WHERE trace_id=?", (status, trace_id))
    def put(self, row):
        with self.connect() as db:
            db.execute("INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?) "
                       "ON CONFLICT(id) DO UPDATE SET status=excluded.status,ended_at=excluded.ended_at,data=excluded.data",
                       (row["id"], row["trace_id"], row.get("parent_id"), row["kind"], row["name"],
                        row["status"], row["started_at"], row.get("ended_at"),
                        json.dumps(row["data"], ensure_ascii=False)))
            if row.get("ended_at") is not None:
                db.execute("INSERT OR IGNORE INTO export_outbox(id) VALUES(?)", (row["id"],))
    def read(self):
        with self.connect() as db:
            traces = [dict(r) for r in db.execute("SELECT * FROM traces")]
            rows = [dict(r) for r in db.execute("SELECT * FROM observations ORDER BY started_at,id")]
            outbox = [dict(r) for r in db.execute("SELECT * FROM export_outbox")]
        for row in rows:
            row["data"] = json.loads(row["data"])
        return {"traces": traces, "observations": rows, "outbox": outbox}
    def pending(self, limit=200):
        with self.connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT o.* FROM observations o JOIN export_outbox e ON e.id=o.id "
                "WHERE e.exported_at IS NULL ORDER BY o.started_at LIMIT ?", (limit,))]
        for row in rows:
            row["data"] = json.loads(row["data"])
        return rows
    def exported(self, ids, error=None):
        import time
        with self.connect() as db:
            for identity in ids:
                db.execute("UPDATE export_outbox SET attempts=attempts+1,exported_at=?,last_error=? WHERE id=?",
                           (None if error else time.time(), error, identity))
    def interrupt_open(self):
        # Called only under the existing task lease when starting a new process segment.
        with self.connect() as db:
            import time
            for row in db.execute("SELECT * FROM observations WHERE ended_at IS NULL AND status='RUNNING'").fetchall():
                data = json.loads(row["data"])
                data["duration_unknown"] = True
                data["end_reason"] = "Recovered after an unclosed process segment; end time is an upper bound"
                db.execute("UPDATE observations SET status='INTERRUPTED', ended_at=?, data=? WHERE id=?",
                           (time.time(), json.dumps(data), row["id"]))
                db.execute("INSERT OR IGNORE INTO export_outbox(id) VALUES(?)", (row["id"],))
