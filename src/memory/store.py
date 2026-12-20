"""Small, persistent, actor-scoped experience store; no LLM or extra dependency."""
import hashlib
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

from . import conventions, embedding


OUTCOMES = {"SUCCEEDED", "FAILED", "CANCELLED", "INVALIDATED"}
SCOPES = {"final", "local", "local_or_failed", "unverified"}
FIELDS = {"task_id", "subtask_id", "attempt", "role", "outcome", "validation_scope",
          "summary", "feedback_summary", "topics", "applicability", "idempotency_key", "convention", "procedure"}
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
    if "procedure" in experience:
        steps = experience["procedure"]
        if (outcome != "SUCCEEDED" or scope != "final" or not conventions.valid_steps(steps)):
            raise ValueError("Invalid procedure")
        record["procedure"] = steps
    if "convention" in experience:
        c = experience["convention"]
        if (outcome != "SUCCEEDED" or scope != "final" or not isinstance(c, dict)
                or set(c) != {"output", "rules"} or not conventions.valid(c["rules"])):
            raise ValueError("Invalid output convention")
        record["convention"] = {"output": _text(c["output"], "output", 240, required=True),
                                "rules": {k: _text(v, k, 96) for k, v in c["rules"].items()}}
        if not conventions.valid(record["convention"]["rules"]):
            raise ValueError("Redacted convention")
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


BILINGUAL_CONCEPTS = (
    ("sqlite", "sql", "database", "db", "数据库", "表结构", "持久化"),
    ("schema", "migration", "migrate", "column", "迁移", "字段", "表迁移"),
    ("slide", "slides", "deck", "presentation", "幻灯片", "演示", "翻页", "重叠"),
    ("booking", "reservation", "room", "预约", "会议室", "预订"),
    ("registration", "workshop", "waitlist", "waiting", "报名", "候补", "工作坊"),
    ("flask", "webapp", "web", "http", "route", "server", "应用", "网页", "服务端", "路由"),
    ("browser", "playwright", "selector", "dom", "浏览器", "选择器", "页面"),
    ("tie", "tiebreaker", "sort", "sorting", "平局", "并列", "排序"),
    ("test", "testing", "unittest", "pytest", "测试", "单测", "验收"),
    ("margin", "valuation", "earnings", "equity", "semiconductor", "fund", "毛利率", "估值", "财报", "半导体", "基金"),
    ("news", "briefing", "press", "citation", "source", "新闻", "简报", "通稿", "来源", "引用"),
    ("dashboard", "chart", "metric", "kpi", "csv", "json", "仪表盘", "图表", "指标", "统计"),
    ("empty", "zero", "zerodivisionerror", "edge", "空输入", "除零", "边界"),
    ("unicode", "casefold", "deduplicate", "去重", "大小写"),
    ("word", "frequency", "词频"),
    ("text", "文本"),
)
_CONCEPT_TOKEN_GROUPS = tuple(
    frozenset(tok for term in group for tok in _tokens(term))
    for group in BILINGUAL_CONCEPTS
)


def _expand_query_tokens(query_tokens):
    """Return synonym tokens expanded across Chinese/English concept groups (excluding originals)."""
    expanded = set()
    for group in _CONCEPT_TOKEN_GROUPS:
        if query_tokens & group:
            expanded.update(group)
    return expanded - query_tokens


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

    def record_outcome_feedback(self, memory_ids, *, succeeded):
        """Record whether a run that injected these memories succeeded or failed."""
        ids = []
        for item in memory_ids or ():
            if isinstance(item, str) and item.strip() and len(item) <= 200:
                ids.append(item.strip())
        unique_ids = sorted(set(ids))
        if not unique_ids or not self.path.is_file():
            return 0
        now = datetime.now(timezone.utc).isoformat()
        succ_inc = 1 if succeeded else 0
        fail_inc = 0 if succeeded else 1
        with self._connect(write=True) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS memory_usage (
                memory_id TEXT PRIMARY KEY,
                injected_count INTEGER NOT NULL DEFAULT 0,
                helped_succeeded_count INTEGER NOT NULL DEFAULT 0,
                helped_failed_count INTEGER NOT NULL DEFAULT 0,
                last_used_at TEXT
            )""")
            for mid in unique_ids:
                db.execute("""INSERT INTO memory_usage
                    (memory_id, injected_count, helped_succeeded_count, helped_failed_count, last_used_at)
                    VALUES (?, 1, ?, ?, ?)
                    ON CONFLICT(memory_id) DO UPDATE SET
                        injected_count = injected_count + 1,
                        helped_succeeded_count = helped_succeeded_count + excluded.helped_succeeded_count,
                        helped_failed_count = helped_failed_count + excluded.helped_failed_count,
                        last_used_at = excluded.last_used_at""",
                    (mid, succ_inc, fail_inc, now))
        return len(unique_ids)

    def retrieve_memory(self, actor_id, role, query, limit=3, *, deduplicate=False, include_shared_role=False,
                        convention_request=None):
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
        expanded_tokens = _expand_query_tokens(query_tokens)
        usage_map = {}
        archived_ids = set()
        semantic_rows = []
        with self._connect() as db:
            if include_shared_role:
                rows = db.execute("SELECT id, actor_id, created_at, record_json FROM experiences "
                                  "WHERE role=?", (role,)).fetchall()
            else:
                rows = db.execute("SELECT id, actor_id, created_at, record_json FROM experiences "
                                  "WHERE actor_id=? AND role=?", (actor_id, role)).fetchall()
            tables = {
                t["name"]
                for t in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "memory_usage" in tables:
                for urow in db.execute(
                    "SELECT memory_id, injected_count, helped_succeeded_count, helped_failed_count FROM memory_usage"
                ).fetchall():
                    usage_map[urow["memory_id"]] = (
                        urow["injected_count"],
                        urow["helped_succeeded_count"],
                        urow["helped_failed_count"],
                    )
            if "archived_memories" in tables:
                archived_ids = {
                    arow["memory_id"]
                    for arow in db.execute("SELECT memory_id FROM archived_memories").fetchall()
                }
            if "semantic_lessons" in tables:
                if include_shared_role:
                    semantic_rows = db.execute(
                        "SELECT id, actor_id, role, topic, summary, source_task_ids, evidence_count, updated_at "
                        "FROM semantic_lessons WHERE role=?", (role,)
                    ).fetchall()
                else:
                    semantic_rows = db.execute(
                        "SELECT id, actor_id, role, topic, summary, source_task_ids, evidence_count, updated_at "
                        "FROM semantic_lessons WHERE actor_id=? AND role=?", (actor_id, role)
                    ).fetchall()
        rows = [row for row in rows if row["id"] not in archived_ids]
        if not rows and not semantic_rows:
            return []
        parsed_rows = []
        df = Counter()
        total_summary_tokens = 0
        for row in rows:
            record = json.loads(row["record_json"])
            is_shared = row["actor_id"] != actor_id
            if is_shared and not (record.get("outcome") == "SUCCEEDED" and record.get("validation_scope") == "final"):
                continue
            topic_toks = _tokens(" ".join(record["topics"]))
            summary_toks = _tokens(record["summary"])
            extra_toks = _tokens(record["feedback_summary"] + " " + record["applicability"])
            all_toks = topic_toks | summary_toks | extra_toks
            for tok in all_toks:
                df[tok] += 1
            total_summary_tokens += len(summary_toks)
            parsed_rows.append((row, record, is_shared, topic_toks, summary_toks, extra_toks))

        if not parsed_rows and not semantic_rows:
            return []
        doc_count = max(len(parsed_rows), 1)
        avg_len = max(total_summary_tokens / doc_count, 1.0)
        now = datetime.now(timezone.utc)

        def _idf(tok):
            freq = df.get(tok, 0)
            return math.log(1.0 + (doc_count - freq + 0.5) / (freq + 0.5))

        def _field_score(field_toks):
            exact = sum(_idf(t) for t in (query_tokens & field_toks))
            cross = 0.75 * sum(_idf(t) for t in (expanded_tokens & field_toks)) if expanded_tokens else 0.0
            return exact + cross

        # Use only actor/role/validation-filtered, non-archived records.
        passages = {row["id"]: rec["summary"] for row, rec, *_ in parsed_rows}
        passages.update({row["id"]: row["summary"] for row in semantic_rows})
        dense = embedding.similarities(query, passages)

        def vector_score(mid):
            # E5 cosines cluster near 1. Scale only above-threshold hits.
            return (dense[mid] - embedding.MIN_SIMILARITY) / (1 - embedding.MIN_SIMILARITY) if mid in dense else 0

        semantic_hits = []
        for srow in semantic_rows:
            s_topic_toks = _tokens(srow["topic"])
            s_summary_toks = _tokens(srow["summary"])
            s_score = 3.0 * _field_score(s_topic_toks) + 2.0 * _field_score(s_summary_toks)
            s_score += 4 * vector_score(srow["id"])
            if not s_score:
                continue
            is_shared_sem = srow["actor_id"] != actor_id
            ownership = 0.85 if is_shared_sem else 1.0
            src_tasks = json.loads(srow["source_task_ids"]) if srow["source_task_ids"] else []
            item = {
                "id": srow["id"], "actor_id": srow["actor_id"], "role": role,
                "source_task_id": src_tasks[0] if src_tasks else srow["id"],
                "source_task_ids": src_tasks,
                "subtask_id": "semantic:" + srow["topic"], "attempt": 1,
                "outcome": "SUCCEEDED", "validation_scope": "final",
                "summary": srow["summary"], "score": round(s_score * ownership, 6),
                "created_at": srow["updated_at"], "layer": "semantic",
                "evidence_count": srow["evidence_count"],
                "injected_count": usage_map.get(srow["id"], (0, 0, 0))[0],
                "helped_succeeded_count": usage_map.get(srow["id"], (0, 0, 0))[1],
            }
            if is_shared_sem:
                item["shared"] = True
            semantic_hits.append(item)
        semantic_hits.sort(key=lambda x: (x["score"], x["evidence_count"], x["created_at"], x["id"]), reverse=True)
        sem_cap = max(1, limit // 2) if limit > 1 else limit
        selected_semantic = semantic_hits[:sem_cap]

        found = []
        convention_hits = []
        request, output = convention_request or ("", None)
        for row, record, is_shared, topic_toks, summary_toks, extra_toks in parsed_rows:
            topic_score = _field_score(topic_toks)
            summary_score = _field_score(summary_toks)
            extra_score = _field_score(extra_toks)
            length_norm = 1.0 / (1.0 + 0.15 * max(0.0, (len(summary_toks) - avg_len) / avg_len))
            raw_score = (
                3.0 * topic_score
                + 2.0 * length_norm * summary_score
                + 1.0 * length_norm * extra_score
            )
            # For multi-term queries over a populated corpus, drop records that only hit a tiny
            # fraction of query terms via ubiquitous low-IDF tokens.
            exact_query_hits = len(query_tokens & (topic_toks | summary_toks | extra_toks))
            if doc_count >= 4 and len(query_tokens) >= 3 and exact_query_hits <= 1 and raw_score < 0.8:
                raw_score = 0
            convention = record.get("convention")
            matches = (output and not is_shared and convention and convention["output"] == output
                       and record["outcome"] == "SUCCEEDED" and record["validation_scope"] == "final")
            cosine = vector_score(row["id"])
            if not (raw_score or cosine or matches):
                continue
            recency = 1.0
            try:
                created_dt = datetime.fromisoformat(row["created_at"])
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=timezone.utc)
                age_days = max(0.0, (now - created_dt).total_seconds() / 86400.0)
                recency = 1.0 / (1.0 + age_days / 180.0)
            except ValueError:
                pass
            injected_count, helped_succ, _helped_fail = usage_map.get(row["id"], (0, 0, 0))
            if injected_count > 0:
                rate = (helped_succ + 1.0) / (injected_count + 2.0)
                utility = 0.8 + 0.4 * rate
            else:
                utility = 1.0
            ownership_factor = 0.85 if is_shared else 1.0
            score = round(raw_score * recency * utility * ownership_factor, 6)
            item = {
                "id": row["id"], "actor_id": row["actor_id"], "role": role,
                "source_task_id": record["task_id"], "subtask_id": record["subtask_id"],
                "attempt": record["attempt"], "outcome": record["outcome"],
                "validation_scope": record["validation_scope"], "summary": _summary(record),
                "score": score, "created_at": row["created_at"],
                "layer": "episodic",
                "injected_count": injected_count, "helped_succeeded_count": helped_succ,
                "_raw_score": raw_score,
            }
            if is_shared:
                item["shared"] = True
            if not is_shared and record.get("procedure"):
                item["procedure"] = record["procedure"]
            if matches:
                convention_hits.append((item, convention["rules"]))
            if raw_score or cosine:
                item["_vector"] = cosine
                item["_weight"] = recency * utility * ownership_factor
                found.append(item)
        filtered = []
        if found:
            if dense:
                # Fuse before lexical pruning, so a semantic-only match can enter the shortlist.
                peak = max(item["_raw_score"] for item in found) or 1.0
                for item in found:
                    item["_raw_score"] = 0.55 * item["_raw_score"] / peak + 0.45 * item["_vector"]
                    item["score"] = round(item["_raw_score"] * item["_weight"], 6)
            best_raw = max(item["_raw_score"] for item in found)
            for item in found:
                if item["_raw_score"] < 0.45 * best_raw:
                    continue
                cleaned = {k: v for k, v in item.items() if not k.startswith("_")}
                filtered.append(cleaned)
        def _rank(item):
            tier = 2 if (item["outcome"] == "SUCCEEDED" and item["validation_scope"] == "final") else (
                1 if item["outcome"] == "SUCCEEDED" else (-1 if item["outcome"] == "INVALIDATED" else 0))
            return (tier, item["score"], item["created_at"], item["id"])
        ordered = selected_semantic + sorted(filtered, key=_rank, reverse=True)
        if convention_hits:
            # Only one version, from this actor. Do not mix conflicting historical rules.
            source, rules = max(convention_hits, key=lambda hit: (hit[0]["created_at"], hit[0]["id"]))
            rules = conventions.applicable(rules, request)
            if rules:
                preferred = {k: v for k, v in source.items() if not k.startswith("_")}
                preferred.update(conventions=rules, summary=conventions.describe(rules))
                ordered = [preferred] + [hit for hit in ordered if hit["id"] != source["id"]]
        if not deduplicate:
            return ordered[:limit]
        unique = []
        seen = set()
        for item in ordered:
            sig = " ".join(item["summary"].casefold().split())
            if sig in seen:
                continue
            seen.add(sig)
            unique.append(item)
            if len(unique) >= limit:
                break
        return unique

    def distill_semantic_lessons(self, *, min_evidence=3, min_helped=2):
        """Deterministically distill verified episodic memories into topic-scoped semantic playbooks."""
        if type(min_evidence) is not int or min_evidence < 1:
            raise ValueError("min_evidence must be a positive integer")
        if type(min_helped) is not int or min_helped < 1:
            raise ValueError("min_helped must be a positive integer")
        if not self.path.is_file():
            return {"distilled": 0, "topics": [], "total_semantic": 0}
        now = datetime.now(timezone.utc).isoformat()
        with self._connect(write=True) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_lessons (
                id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, role TEXT NOT NULL,
                topic TEXT NOT NULL, summary TEXT NOT NULL,
                source_memory_ids TEXT NOT NULL, source_task_ids TEXT NOT NULL,
                evidence_count INTEGER NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(actor_id, role, topic)
            )""")
            tables = {
                t["name"]
                for t in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            archived_ids = (
                {r["memory_id"] for r in db.execute("SELECT memory_id FROM archived_memories").fetchall()}
                if "archived_memories" in tables else set()
            )
            usage_map = (
                {r["memory_id"]: r["helped_succeeded_count"]
                 for r in db.execute("SELECT memory_id, helped_succeeded_count FROM memory_usage").fetchall()}
                if "memory_usage" in tables else {}
            )
            rows = db.execute(
                "SELECT id, actor_id, role, record_json, created_at FROM experiences ORDER BY created_at DESC"
            ).fetchall()
            groups = {}
            for row in rows:
                if row["id"] in archived_ids:
                    continue
                try:
                    rec = json.loads(row["record_json"])
                except ValueError:
                    continue
                if rec.get("outcome") != "SUCCEEDED" or rec.get("validation_scope") != "final":
                    continue
                for topic in rec.get("topics") or ():
                    if not isinstance(topic, str) or topic == "general":
                        continue
                    groups.setdefault((row["actor_id"], row["role"], topic), []).append((row, rec))

            distilled_topics = []
            for (actor_id, role, topic), members in sorted(groups.items()):
                helped_total = sum(usage_map.get(r["id"], 0) for r, _ in members)
                if len(members) < min_evidence and helped_total < min_helped:
                    continue
                # Rank members by utility first, then rework-rich concrete summaries, then recency
                ranked = sorted(
                    members,
                    key=lambda pair: (
                        usage_map.get(pair[0]["id"], 0),
                        "返工修复要点" in pair[1].get("summary", ""),
                        len(pair[1].get("applicability", "")),
                        pair[0]["created_at"],
                    ),
                    reverse=True,
                )
                points = []
                seen_pts = set()
                src_mids = []
                src_tids = []
                for r, rec in ranked:
                    src_mids.append(r["id"])
                    if rec["task_id"] not in src_tids:
                        src_tids.append(rec["task_id"])
                    pt = rec["summary"].strip()
                    sig = " ".join(pt.casefold().split())
                    if sig not in seen_pts and len(points) < 3:
                        seen_pts.add(sig)
                        points.append(pt[:280])
                body = " | ".join(points)
                summary = _text(
                    f"[SEMANTIC; topic={topic}; evidence={len(members)}] {body}",
                    "summary",
                    1200,
                    required=True,
                )
                sem_id = "sem_" + hashlib.sha256(
                    json.dumps([actor_id, role, topic], ensure_ascii=False).encode()
                ).hexdigest()[:32]
                db.execute("""INSERT INTO semantic_lessons
                    (id, actor_id, role, topic, summary, source_memory_ids, source_task_ids, evidence_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(actor_id, role, topic) DO UPDATE SET
                        summary = excluded.summary,
                        source_memory_ids = excluded.source_memory_ids,
                        source_task_ids = excluded.source_task_ids,
                        evidence_count = excluded.evidence_count,
                        updated_at = excluded.updated_at""",
                    (sem_id, actor_id, role, topic, summary,
                     json.dumps(src_mids[:20], ensure_ascii=False),
                     json.dumps(src_tids[:20], ensure_ascii=False),
                     len(members), now))
                distilled_topics.append(f"{actor_id}:{role}:{topic}")
            total_semantic = db.execute("SELECT COUNT(*) FROM semantic_lessons").fetchone()[0]
        return {"distilled": len(distilled_topics), "topics": distilled_topics, "total_semantic": total_semantic}

    def archive_low_utility(self, *, min_injections=3, max_success_rate=0.0):
        """Move persistently unhelpful memories from hot retrieval to cold archive (audit preserved)."""
        if type(min_injections) is not int or min_injections < 1:
            raise ValueError("min_injections must be a positive integer")
        if not self.path.is_file():
            return {"archived": 0, "total_archived": 0, "archived_ids": []}
        now = datetime.now(timezone.utc).isoformat()
        newly_archived = []
        with self._connect(write=True) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS archived_memories (
                memory_id TEXT PRIMARY KEY, reason TEXT NOT NULL, archived_at TEXT NOT NULL
            )""")
            has_usage = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_usage'"
            ).fetchone()
            if has_usage:
                rows = db.execute(
                    "SELECT memory_id, injected_count, helped_succeeded_count FROM memory_usage "
                    "WHERE injected_count >= ?", (min_injections,)
                ).fetchall()
                for row in rows:
                    rate = row["helped_succeeded_count"] / max(row["injected_count"], 1)
                    if rate <= max_success_rate:
                        cur = db.execute(
                            "INSERT OR IGNORE INTO archived_memories(memory_id, reason, archived_at) VALUES(?,?,?)",
                            (row["memory_id"], f"low_utility({row['helped_succeeded_count']}/{row['injected_count']})", now),
                        )
                        if cur.rowcount == 1:
                            newly_archived.append(row["memory_id"])
            total_archived = db.execute("SELECT COUNT(*) FROM archived_memories").fetchone()[0]
        return {"archived": len(newly_archived), "total_archived": total_archived, "archived_ids": newly_archived}

    def stats(self):
        """Return size, row counts, actor/role breakdown, duplicate count, usage, semantic & cold stats."""
        if not self.path.is_file():
            return {"exists": False, "path": str(self.path), "size_bytes": 0,
                    "total": 0, "unique_lessons": 0, "duplicate_rows": 0, "by_actor_role": {},
                    "usage_tracked": 0, "total_injections": 0, "helped_succeeded": 0, "low_utility_ids": [],
                    "semantic_lessons": 0, "archived_count": 0}
        with self._connect() as db:
            rows = db.execute("SELECT id, actor_id, role, record_json FROM experiences").fetchall()
            tables = {
                t["name"]
                for t in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            usage_rows = (
                db.execute("SELECT memory_id, injected_count, helped_succeeded_count, helped_failed_count FROM memory_usage").fetchall()
                if "memory_usage" in tables else []
            )
            semantic_count = (
                db.execute("SELECT COUNT(*) FROM semantic_lessons").fetchone()[0]
                if "semantic_lessons" in tables else 0
            )
            archived_count = (
                db.execute("SELECT COUNT(*) FROM archived_memories").fetchone()[0]
                if "archived_memories" in tables else 0
            )
        by_actor_role = Counter()
        signatures = set()
        existing_ids = set()
        for row in rows:
            existing_ids.add(row["id"])
            by_actor_role[f"{row['actor_id']}:{row['role']}"] += 1
            try:
                rec = json.loads(row["record_json"])
            except ValueError:
                continue
            sig = (
                row["actor_id"], row["role"], rec.get("outcome"), rec.get("validation_scope"),
                tuple(rec.get("topics") or ()), rec.get("summary"),
                rec.get("feedback_summary"), rec.get("applicability"),
            )
            signatures.add(sig)
        total_injections = 0
        helped_succeeded = 0
        low_utility_ids = []
        tracked = 0
        for urow in usage_rows:
            if urow["memory_id"] not in existing_ids:
                continue
            tracked += 1
            total_injections += urow["injected_count"]
            helped_succeeded += urow["helped_succeeded_count"]
            if urow["injected_count"] >= 3 and urow["helped_succeeded_count"] == 0:
                low_utility_ids.append(urow["memory_id"])
        total = len(rows)
        unique_lessons = len(signatures)
        return {
            "exists": True,
            "path": str(self.path),
            "size_bytes": self.path.stat().st_size,
            "total": total,
            "unique_lessons": unique_lessons,
            "duplicate_rows": max(0, total - unique_lessons),
            "by_actor_role": dict(sorted(by_actor_role.items())),
            "usage_tracked": tracked,
            "total_injections": total_injections,
            "helped_succeeded": helped_succeeded,
            "low_utility_ids": low_utility_ids,
            "semantic_lessons": semantic_count,
            "archived_count": archived_count,
        }

    def prune_duplicates(self, *, keep_latest=1):
        """Remove older duplicate-content records, keeping newest keep_latest copies per unique lesson."""
        if type(keep_latest) is not int or keep_latest < 1:
            raise ValueError("keep_latest must be a positive integer")
        if not self.path.is_file():
            return {"removed": 0, "remaining": 0, "before_bytes": 0, "after_bytes": 0}
        before_bytes = self.path.stat().st_size
        to_delete = []
        with self._connect(write=True) as db, db:
            rows = db.execute(
                "SELECT id, actor_id, role, record_json, created_at FROM experiences "
                "ORDER BY created_at DESC, id DESC"
            ).fetchall()
            counts = Counter()
            for row in rows:
                try:
                    rec = json.loads(row["record_json"])
                except ValueError:
                    continue
                sig = (
                    row["actor_id"], row["role"], rec.get("outcome"), rec.get("validation_scope"),
                    tuple(rec.get("topics") or ()), rec.get("summary"),
                    rec.get("feedback_summary"), rec.get("applicability"),
                )
                counts[sig] += 1
                if counts[sig] > keep_latest:
                    to_delete.append((row["id"],))
            if to_delete:
                db.executemany("DELETE FROM experiences WHERE id=?", to_delete)
            remaining = db.execute("SELECT COUNT(*) FROM experiences").fetchone()[0]
        if to_delete:
            conn = sqlite3.connect(self.path, timeout=30)
            try:
                conn.execute("VACUUM")
            finally:
                conn.close()
        after_bytes = self.path.stat().st_size if self.path.is_file() else 0
        return {
            "removed": len(to_delete),
            "remaining": remaining,
            "before_bytes": before_bytes,
            "after_bytes": after_bytes,
        }
