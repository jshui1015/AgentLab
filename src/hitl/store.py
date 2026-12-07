from __future__ import annotations

import json
import sqlite3
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path


REQUEST_COLUMNS = (
    "id, task_id, subtask_id, requesting_agent_id, attempt, kind, question, "
    "action_name, action_json, action_digest, target, status, response, reason, "
    "created_at, resolved_at"
)
EXECUTION_COLUMNS = (
    "id, execution_key, request_id, task_id, subtask_id, agent_id, attempt, "
    "action_name, action_digest, status, result_json, created_at, started_at, finished_at"
)


class ApprovalStore:
    """SQLite persistence for human requests and tool execution records."""

    def __init__(self, path: Path, *, read_only=False, initialize=True):
        self.path = Path(path).resolve()
        self.read_only = read_only
        self.initialize = initialize
        if read_only or not initialize:
            if not self.path.is_file():
                raise FileNotFoundError("找不到审批数据库")
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize()

    def _signature(self):
        def signature(path):
            try:
                info = path.stat()
                return (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            except FileNotFoundError:
                return None
        return (signature(self.path), signature(Path(str(self.path) + "-wal")))

    @contextmanager
    def _snapshot(self):
        # A normal SQLite ro connection can create WAL/SHM files in the source
        # directory. Copy a stable DB+WAL pair and rebuild the index only in /tmp.
        with tempfile.TemporaryDirectory(prefix="agentlab-approval-query-") as folder:
            target = Path(folder) / "approval.sqlite"
            wal = Path(str(self.path) + "-wal")
            target_wal = Path(str(target) + "-wal")
            for _ in range(3):
                before = self._signature()
                if before[0] is None:
                    raise FileNotFoundError("找不到审批数据库")
                try:
                    shutil.copyfile(self.path, target)
                    if before[1] is not None:
                        shutil.copyfile(wal, target_wal)
                    else:
                        target_wal.unlink(missing_ok=True)
                except FileNotFoundError:
                    continue  # A checkpoint may have removed WAL while copying.
                if before == self._signature():
                    yield target
                    return
            raise ValueError("审批记录正在变化，无法取得一致快照，请重试")

    @contextmanager
    def _connect(self):
        if self.read_only:
            with self._snapshot() as path:
                connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)
                connection.row_factory = sqlite3.Row
                try:
                    yield connection
                finally:
                    connection.close()
        else:
            # initialize=False opens an existing database without changing its
            # schema or journal mode, and never silently creates a missing DB.
            connection = (sqlite3.connect(self.path, timeout=30) if self.initialize else
                          sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=30))
            connection.row_factory = sqlite3.Row
            try:
                yield connection
            finally:
                connection.close()

    def _initialize(self):
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS human_requests (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    subtask_id TEXT,
                    requesting_agent_id TEXT NOT NULL,
                    attempt INTEGER NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('clarification', 'approval')),
                    question TEXT NOT NULL,
                    action_name TEXT,
                    action_json TEXT,
                    action_digest TEXT,
                    target TEXT,
                    status TEXT NOT NULL CHECK(status IN ('PENDING', 'ANSWERED', 'APPROVED', 'REJECTED')),
                    response TEXT,
                    reason TEXT,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_requests_task_status
                    ON human_requests(task_id, status, created_at);

                CREATE TABLE IF NOT EXISTS executions (
                    id TEXT PRIMARY KEY,
                    execution_key TEXT UNIQUE,
                    request_id TEXT UNIQUE,
                    task_id TEXT NOT NULL,
                    subtask_id TEXT,
                    agent_id TEXT NOT NULL,
                    attempt INTEGER NOT NULL,
                    action_name TEXT NOT NULL,
                    action_digest TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'UNKNOWN')),
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    FOREIGN KEY(request_id) REFERENCES human_requests(id)
                );
                CREATE INDEX IF NOT EXISTS idx_executions_task
                    ON executions(task_id, created_at);
                """
            )
            db.commit()

    def create_request(self, record: dict) -> dict:
        with self._connect() as db:
            db.execute(
                f"INSERT INTO human_requests ({REQUEST_COLUMNS}) VALUES ({','.join('?' for _ in range(16))})",
                (
                    record["id"], record["task_id"], record.get("subtask_id"),
                    record["requesting_agent_id"], record["attempt"], record["kind"],
                    record["question"], record.get("action_name"), record.get("action_json"),
                    record.get("action_digest"), record.get("target"), record["status"],
                    record.get("response"), record.get("reason"), record["created_at"],
                    record.get("resolved_at"),
                ),
            )
            db.commit()
        return self.get_request(record["task_id"], record["id"])

    def get_request(self, task_id: str, request_id: str) -> dict:
        with self._connect() as db:
            row = db.execute(
                f"SELECT {REQUEST_COLUMNS} FROM human_requests WHERE id=? AND task_id=?",
                (request_id, task_id),
            ).fetchone()
        if row is None:
            raise ValueError("人工请求不存在")
        return self._request_record(row)

    def list_requests(self, task_id: str, status: str = "PENDING") -> list[dict]:
        with self._connect() as db:
            if status is None:
                rows = db.execute(
                    f"SELECT {REQUEST_COLUMNS} FROM human_requests WHERE task_id=? ORDER BY created_at",
                    (task_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    f"SELECT {REQUEST_COLUMNS} FROM human_requests "
                    "WHERE task_id=? AND status=? ORDER BY created_at",
                    (task_id, status),
                ).fetchall()
        return [self._request_record(row) for row in rows]

    def find_pending_approval(
        self,
        task_id: str,
        subtask_id: str | None,
        agent_id: str,
        attempt: int,
        action_name: str,
        action_digest: str,
    ) -> dict | None:
        with self._connect() as db:
            row = db.execute(
                f"SELECT {REQUEST_COLUMNS} FROM human_requests "
                "WHERE task_id=? AND subtask_id IS ? AND requesting_agent_id=? "
                "AND attempt=? AND kind='approval' AND status='PENDING' "
                "AND action_name=? AND action_digest=? ORDER BY created_at LIMIT 1",
                (task_id, subtask_id, agent_id, attempt, action_name, action_digest),
            ).fetchone()
        return self._request_record(row) if row else None

    def resolve_request(
        self,
        task_id: str,
        request_id: str,
        expected_kind: str,
        status: str,
        response: str | None,
        reason: str | None,
        resolved_at: str,
    ) -> dict:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    f"SELECT {REQUEST_COLUMNS} FROM human_requests WHERE id=? AND task_id=?",
                    (request_id, task_id),
                ).fetchone()
                if row is None:
                    raise ValueError("人工请求不存在")
                current = self._request_record(row)
                if current["kind"] != expected_kind:
                    raise ValueError("人工请求类型不匹配")
                if current["status"] == status:
                    if current.get("response") == response and current.get("reason") == reason:
                        db.commit()
                        return current
                    raise ValueError("该请求已用不同结果处理")
                if current["status"] != "PENDING":
                    raise ValueError(f"该请求已经处于 {current['status']} 状态")
                db.execute(
                    "UPDATE human_requests SET status=?, response=?, reason=?, resolved_at=? WHERE id=?",
                    (status, response, reason, resolved_at, request_id),
                )
                db.commit()
            except BaseException:
                db.rollback()
                raise
        return self.get_request(task_id, request_id)

    def find_successful_approved_execution(self, task_id, subtask_id, agent_id, attempt, action_digest):
        with self._connect() as db:
            row = db.execute(
                f"SELECT {EXECUTION_COLUMNS} FROM executions "
                "WHERE task_id=? AND subtask_id IS ? AND agent_id=? AND attempt=? "
                "AND action_name='run_python' AND action_digest=? AND status='SUCCEEDED' "
                "AND request_id IN (SELECT id FROM human_requests WHERE status='APPROVED') "
                "ORDER BY created_at DESC LIMIT 1",
                (task_id, subtask_id, agent_id, attempt, action_digest),
            ).fetchone()
        return self._execution_record(row) if row else None

    def record_authorization_reuse(self, execution_id, source_request_id):
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS authorization_reuse(execution_id TEXT PRIMARY KEY, source_request_id TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO authorization_reuse VALUES(?,?)",(execution_id,source_request_id))
            db.commit()

    def find_execution_for_request(self, request_id):
        with self._connect() as db:
            row = db.execute(f"SELECT {EXECUTION_COLUMNS} FROM executions WHERE request_id=?", (request_id,)).fetchone()
        return self._execution_record(row) if row else None

    def begin_execution(self, record: dict) -> tuple[dict, bool]:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if record.get("request_id"):
                    row = db.execute(
                        f"SELECT {EXECUTION_COLUMNS} FROM executions WHERE request_id=?",
                        (record["request_id"],),
                    ).fetchone()
                    if row is not None:
                        db.commit()
                        return self._execution_record(row), False
                if record.get("execution_key"):
                    row = db.execute(
                        f"SELECT {EXECUTION_COLUMNS} FROM executions WHERE execution_key=?",
                        (record["execution_key"],),
                    ).fetchone()
                    if row is not None:
                        db.commit()
                        return self._execution_record(row), False
                db.execute(
                    f"INSERT INTO executions ({EXECUTION_COLUMNS}) VALUES ({','.join('?' for _ in range(14))})",
                    (
                        record["id"], record.get("execution_key"), record.get("request_id"),
                        record["task_id"], record.get("subtask_id"), record["agent_id"],
                        record["attempt"], record["action_name"], record["action_digest"],
                        "RUNNING", None, record["created_at"], record["created_at"], None,
                    ),
                )
                db.commit()
            except BaseException:
                db.rollback()
                raise
        return self.get_execution(record["id"]), True

    def finish_execution(self, execution_id: str, status: str, result: dict, finished_at: str) -> dict:
        if status not in {"SUCCEEDED", "FAILED", "UNKNOWN"}:
            raise ValueError("执行终态只能是 SUCCEEDED、FAILED 或 UNKNOWN")
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    f"SELECT {EXECUTION_COLUMNS} FROM executions WHERE id=?",
                    (execution_id,),
                ).fetchone()
                if row is None:
                    raise ValueError("执行记录不存在")
                current = self._execution_record(row)
                if current["status"] != "RUNNING":
                    if current["status"] == status and current.get("result") == result:
                        db.commit()
                        return current
                    raise ValueError("执行记录已经结束，不能修改结果")
                db.execute(
                    "UPDATE executions SET status=?, result_json=?, finished_at=? WHERE id=?",
                    (status, encoded, finished_at, execution_id),
                )
                db.commit()
            except BaseException:
                db.rollback()
                raise
        return self.get_execution(execution_id)

    def get_execution(self, execution_id: str) -> dict:
        with self._connect() as db:
            row = db.execute(
                f"SELECT {EXECUTION_COLUMNS} FROM executions WHERE id=?",
                (execution_id,),
            ).fetchone()
        if row is None:
            raise ValueError("执行记录不存在")
        return self._execution_record(row)

    @staticmethod
    def _request_record(row: sqlite3.Row) -> dict:
        record = dict(row)
        record["action"] = json.loads(record.pop("action_json")) if record.get("action_json") else None
        return record

    @staticmethod
    def _execution_record(row: sqlite3.Row) -> dict:
        record = dict(row)
        record["result"] = json.loads(record.pop("result_json")) if record.get("result_json") else None
        return record
