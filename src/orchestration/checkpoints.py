"""Atomic JSON checkpoints in SQLite; no credentials or executable deserialization."""
import json
import sqlite3
import os
from contextlib import contextmanager
from pathlib import Path


class RecoveryRequired(ValueError):
    pass


class CheckpointStore:
    def __init__(self, path, *, initialize=True):
        self.path = Path(path)
        self.initialize = initialize
        if not initialize:
            if not self.path.is_file():
                raise FileNotFoundError("找不到该运行的检查点")
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS checkpoints (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")

    @contextmanager
    def connect(self):
        connection = (sqlite3.connect(self.path) if self.initialize else
                      sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True))
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def save(self, payload):
        encoded = json.dumps({"version": 1, **payload}, ensure_ascii=False, allow_nan=False)
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO checkpoints VALUES (1, ?)", (encoded,))

    def load(self):
        with self.connect() as db:
            row = db.execute("SELECT payload FROM checkpoints WHERE id=1").fetchone()
        if not row:
            raise ValueError("检查点尚未创建")
        data = json.loads(row[0])
        if data.get("version") != 1:
            raise ValueError("不支持的检查点版本")
        return data

    @contextmanager
    def lease(self):
        # OS releases the advisory lock even when the process exits unexpectedly.
        lock_path = self.path.with_suffix(".lock")
        with lock_path.open("a+b") as stream:
            stream.seek(0, 2)
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise ValueError("该任务已由另一个进程运行") from None
            try:
                yield
            finally:
                stream.seek(0)
                if os.name == "nt":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
