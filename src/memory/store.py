"""Small, persistent, actor-scoped experience store; no LLM or extra dependency."""
import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath


OUTCOMES = {"SUCCEEDED", "FAILED", "CANCELLED", "INVALIDATED"}
SCOPES = {"final", "local", "local_or_failed", "unverified"}
FIELDS = {"task_id", "subtask_id", "attempt", "role", "outcome", "validation_scope",
          "summary", "feedback_summary", "topics", "applicability", "idempotency_key"}
STOP_WORDS = {"a", "an", "the", "and", "or", "to", "of", "in", "for", "is", "on",
              "with", "task", "tasks", "agent", "agents", "please", "use", "using",
              "this", "that", "from", "should", "must"}
REDACTED = "[REDACTED]"
SECRET_PATTERNS = (
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
    r"(?i)https?://[^\s/@]+:[^\s/@]+@[^\s]+",
    r"(?i)(?:authorization\s*[:=]\s*)?bearer\s+[a-z0-9._~+/=-]+",
    r'''(?i)\b(?:api[_ -]?key|access[_ -]?token|secret|password|authorization)\b\s*[:=]\s*(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\r\n,;]+)''',
    r"\b(?:sk[-_][A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{12,})\b",
)
SENSITIVE_MARKER = re.compile(r"(?i)(api[_-]?key|password|authorization|bearer|BEGIN .*PRIVATE KEY)")


def _identity(value, field):
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > 200 or any(ord(char) < 32 for char in value)):
        raise ValueError(f"{field} must be a nonempty identity without surrounding whitespace or controls")
    return value


def _text(value, field, maximum, *, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    for pattern in SECRET_PATTERNS:
        value = re.sub(pattern, REDACTED, value)
    value = " ".join(value.split())
    if SENSITIVE_MARKER.search(value):
        raise ValueError(f"{field} contains a sensitive marker; supply a curated summary")
    if len(value) > maximum or (required and not value):
        raise ValueError(f"{field} is empty or exceeds its size limit")
    return value


def _normalize(actor_id, experience):
    _identity(actor_id, "actor_id")
    if not isinstance(experience, dict) or set(experience) - FIELDS:
        # Raw messages, action arguments, credentials and arbitrary logs are not accepted.
        raise ValueError("experience must contain only the documented summary fields")
    record = {key: _identity(experience.get(key), key) for key in ("task_id", "subtask_id", "role")}
    attempt = experience.get("attempt")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("attempt must be a positive integer")
    outcome = experience.get("outcome")
    scope = experience.get("validation_scope", "unverified")
    if not isinstance(outcome, str) or outcome not in OUTCOMES:
        raise ValueError("only terminal outcomes can be recorded")
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError("validation_scope is invalid")
    topics = experience.get("topics", [])
    if not isinstance(topics, (list, tuple)) or len(topics) > 16:
        raise ValueError("topics must contain at most 16 short labels")
    labels = sorted({_text(topic, "topic", 64, required=True) for topic in topics})
    if "idempotency_key" in experience:
        _identity(experience["idempotency_key"], "idempotency_key")
    record.update(attempt=attempt, outcome=outcome, validation_scope=scope, topics=labels,
                  summary=_text(experience.get("summary"), "summary", 1200, required=True),
                  feedback_summary=_text(experience.get("feedback_summary", ""), "feedback_summary", 400),
                  applicability=_text(experience.get("applicability", ""), "applicability", 200))
    return record


def _tokens(value):
    words = set()
    for part in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", value.casefold()):
        if part in STOP_WORDS:
            continue
        if re.fullmatch(r"[\u3400-\u9fff]+", part):
            words.update(part[index:index + 2] for index in range(max(1, len(part) - 1)))
        else:
            words.add(part)
    return words


def _summary(record):
    # The existing adapter forwards only summary + provenance, so include outcome here.
    summary = f"[{record['outcome']}; validation_scope={record['validation_scope']}] {record['summary']}"
    if record["feedback_summary"]:
        summary += " Feedback: " + record["feedback_summary"]
    if record["applicability"]:
        summary += " Applies when: " + record["applicability"]
    return summary


def _database_uri(path):
    # Windows resolve() may yield an extended-length drive path under concurrent
    # file creation. file://%3F/... is not a valid SQLite URI authority.
    text=str(path)
    if text.startswith("\\\\?\\") and re.match(r"[A-Za-z]:[\\/]",text[4:]):
        return PureWindowsPath(text[4:]).as_uri()
    return path.as_uri()


class MemoryStore:
    """Scope reads by actor AND role. Callers must supply a runtime-bound identity.

    Identity arguments are not a user authentication mechanism. The database must
    remain outside agent tool workspaces and container mounts.
    """

    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def _connect(self, *, write=False):
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        mode = "rwc" if write else "ro"
        db = sqlite3.connect(_database_uri(self.path) + "?mode=" + mode, uri=True, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def record_experience(self, actor_id, experience):
        record = _normalize(actor_id, experience)
        identity = [actor_id, record["task_id"], record["subtask_id"], record["attempt"]]
        memory_id = "mem_" + hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
        payload = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect(write=True) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS experiences (
                id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, role TEXT NOT NULL,
                task_id TEXT NOT NULL, subtask_id TEXT NOT NULL,
                attempt INTEGER NOT NULL CHECK(attempt > 0), record_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(actor_id, task_id, subtask_id, attempt)
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS memory_actor_role ON experiences(actor_id, role)")
            db.execute("""INSERT INTO experiences
                (id, actor_id, role, task_id, subtask_id, attempt, record_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(actor_id, task_id, subtask_id, attempt) DO NOTHING""",
                (memory_id, actor_id, record["role"], record["task_id"], record["subtask_id"],
                 record["attempt"], payload, created_at))
            row = db.execute("SELECT id, record_json FROM experiences WHERE id=?", (memory_id,)).fetchone()
            if row is None or row["record_json"] != payload:
                raise ValueError("experience identity already exists with different content")
        return row["id"]

    def retrieve_memory(self, actor_id, role, query, limit=3):
        _identity(actor_id, "actor_id")
        _identity(role, "role")
        if not isinstance(query, str) or not query.strip() or len(query) > 10000:
            raise ValueError("query must contain 1 to 10000 characters")
        if type(limit) is not int or not 0 <= limit <= 20:
            raise ValueError("limit must be an integer from 0 to 20")
        if not limit or not self.path.is_file():
            return []
        query_tokens = _tokens(query)
        if not query_tokens:
            return []
        with self._connect() as db:
            rows = db.execute("SELECT id, created_at, record_json FROM experiences "
                              "WHERE actor_id=? AND role=?", (actor_id, role)).fetchall()
        found = []
        for row in rows:
            record = json.loads(row["record_json"])
            score = (3 * len(query_tokens & _tokens(" ".join(record["topics"])))
                     + 2 * len(query_tokens & _tokens(record["summary"]))
                     + len(query_tokens & _tokens(record["feedback_summary"] + " " + record["applicability"])))
            if score:
                found.append({"id": row["id"], "actor_id": actor_id, "role": role,
                              "source_task_id": record["task_id"], "subtask_id": record["subtask_id"],
                              "attempt": record["attempt"], "outcome": record["outcome"],
                              "validation_scope": record["validation_scope"], "summary": _summary(record),
                              "score": score, "created_at": row["created_at"]})
        def _rank(item):
            tier = 2 if (item["outcome"] == "SUCCEEDED" and item["validation_scope"] == "final") else (
                1 if item["outcome"] == "SUCCEEDED" else (-1 if item["outcome"] == "INVALIDATED" else 0))
            return (tier, item["score"], item["created_at"], item["id"])
        return sorted(found, key=_rank, reverse=True)[:limit]
