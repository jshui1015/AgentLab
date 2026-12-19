"""Explicit local exports from a saved conversation, never from rendered chat HTML."""
from contextlib import closing
from datetime import datetime, timezone
from html import escape
import json
import re
import sqlite3
from zipfile import ZipFile, ZIP_DEFLATED

from src.application import chat, human_requests, messaging, runs
from src.application.local_files import _local_client
from src.observability.redaction import redact
from src.orchestration.checkpoints import CheckpointStore

_ID = re.compile(r"[a-f0-9]{32}")
_HUMAN = messaging.CLI_HUMAN


def _clean(text):
    text = redact(text)
    return re.sub(r'(?i)(?:/Users/|/home/|[a-z]:\\Users\\)[^\s/\\]+', '~', text)


def _time(record):
    value = record.get("created_at")
    if not value:
        return float("-inf")
    try:
        parsed = datetime.fromisoformat(value)
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError, OverflowError):
        return float("-inf")


def _entry(sender, recipients, content, kind, when, *, run="", node="", identity=""):
    return dict(sender=_clean(sender), recipients=[_clean(r) for r in recipients],
                content=_clean(content), kind=_clean(kind), created_at=when,
                run_id=run, subtask_id=_clean(node or ""), id=_clean(identity))


def _message(message, run="", content=None):
    return _entry(message["sender_id"], message["recipient_ids"],
                  message["content"] if content is None else content, message["kind"],
                  message.get("created_at"), run=run, node=message.get("subtask_id"), identity=message["id"])


def _read_run(identity):
    if not isinstance(identity, str) or not _ID.fullmatch(identity):
        raise ValueError("Invalid saved run reference.")
    root = runs.PROJECT_ROOT.resolve() / "runs" / identity
    if root.resolve() != root:
        raise ValueError("Invalid run location.")
    return runs.read_run_checkpoint(identity)


def _group(group_id):
    saved = _read_run(group_id)
    meta = saved["metadata"]
    conversation = saved["negotiation"]["conversation_id"]
    router = messaging._restore_router(saved)
    group = next((c for c in router.conversations(_HUMAN)
                  if c.kind == "group" and c.id == conversation), None)
    if not group or meta.get("task"):
        raise ValueError("Select a saved team.")
    launches = meta.get("group_launches", {})
    records, children = [], {}
    for message in router.history(_HUMAN, group.id):
        launch = launches.get(message.id, {})
        origin = launch.get("origin", {})
        child = origin.get("child_run_id", "")
        if (message.kind == "task_request" and origin.get("source_run_id") == group_id
                and origin.get("conversation_id") == conversation and origin.get("message_id") == message.id
                and _ID.fullmatch(child) and not launch.get("clarification")):
            children[child] = origin
        run = child if message.kind == "task_request" else message.task_id
        records.append(_entry(message.sender_id, message.recipient_ids, message.content, message.kind,
                              message.created_at, run=run if _ID.fullmatch(run or "") else "", node=message.subtask_id, identity=message.id))
    return meta.get("scenario") or "Team", records, children, []


def _linked_versions(session_id):
    """Continuations may be recorded only in the durable conversation index."""
    path = runs.PROJECT_ROOT.resolve() / "runs" / "conversation-state.sqlite"
    if not path.is_file() or path.resolve() != path:
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        match = db.execute("SELECT state FROM conversations WHERE id=?", ("chat:" + session_id,)).fetchone()
    if match:
        state = json.loads(match[0])
        for item in [*state.get("requests", []), state]:
            if item.get("current_run_id"):
                yield item["current_run_id"]
        for delivery in state.get("deliveries", []):
            yield from delivery.get("versions", [])


def _chat(session_id):
    path = chat._session_path(session_id)
    expected = chat.PROJECT_ROOT.resolve() / "runs" / "chats" / session_id / "conversation.sqlite"
    if path.resolve() != expected:
        raise ValueError("Invalid chat location.")
    record = chat._load(CheckpointStore(path, initialize=False), session_id)
    records, children = [], {}
    for m in chat.history_messages(record):
        # Only server-persisted references may link to a run. Ignore IDs in prose.
        run = m.get("run_id") or ""
        if run and _ID.fullmatch(run):
            children[run] = None
        user = m["role"] == "user"
        records.append(_entry(_HUMAN if user else "assistant", ["assistant" if user else _HUMAN],
                              m["content"], m.get("kind", "chat"), m.get("created_at"),
                              run=run, identity=m.get("id", "")))
    if record.get("latest_run_id"):
        children[record["latest_run_id"]] = None
    warnings = []
    try:
        for run in _linked_versions(session_id):
            if isinstance(run, str) and _ID.fullmatch(run):
                children[run] = None
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        warnings.append("Some saved delivery links could not be read.")
    return "Chat", records, children, warnings


def _negotiation(saved, run):
    """Task-scoped coordination log. Exclude DMs and unrelated targeted messages."""
    state = saved.get("negotiation") or {}
    if not state.get("router"):
        if saved.get("nodes"):
            raise ValueError("No saved agent messages.")
        return
    router = messaging._restore_router(saved)
    channel = next((c for c in router.conversations(_HUMAN)
                    if c.id == state["conversation_id"] and c.kind == "group"), None)
    if not channel:
        raise ValueError("Team conversation is unavailable.")
    visible = {m.id for m in router.history(_HUMAN, channel.id)}
    nodes = {n["id"]: n.get("assigned_agent_id") for n in saved["nodes"]}
    # Only include task exchanges generated by the negotiation protocol. A CLI
    # message addressed to another member is never a negotiation action.
    actions = {(e.get("subtask_id"), e.get("actor_id"), e.get("action"),
                args.get("recipient_id"), args.get("question", args.get("content")))
               for e in state.get("events", []) for args in [e.get("arguments") or {}]}
    pending_help = set()
    coordinators = {}
    for m in state["router"]["messages"]:
        if m["conversation_id"] != channel.id or m.get("task_id") != run:
            continue
        if m["id"] in visible:
            yield _message(m, run)
            continue
        node, sender, kind = m.get("subtask_id"), m["sender_id"], m["kind"]
        if node not in nodes or len(m["recipient_ids"]) != 1 or sender.startswith("human:"):
            continue
        recipient = m["recipient_ids"][0]
        if recipient.startswith("human:"):
            continue
        if kind == "delegate" and recipient == nodes[node]:
            coordinators[node] = sender
            # Dependency payloads can include artifacts, tool output and private context.
            body = json.loads(m["content"])
            fields = {key: body[key] for key in ("goal", "acceptance_criteria", "inputs", "outputs") if key in body}
            yield _message(m, run, json.dumps(fields, ensure_ascii=False, indent=2))
        elif kind in ("accept", "reject") and sender == nodes[node] and recipient == coordinators.get(node):
            yield _message(m, run)
        elif kind in ("text", "help") and (node, sender, "request_help" if kind == "help" else "send_message",
                                           recipient, m["content"]) in actions:
            if kind == "help":
                pending_help.add((node, recipient, sender))
            yield _message(m, run)
        elif kind == "result" and (node, sender, recipient) in pending_help:
            pending_help.remove((node, sender, recipient))
            yield _message(m, run)
        elif sender == coordinators.get(node) and recipient == nodes[node]:
            if kind == "text" and m["content"].startswith("旧结果已失效，必须重新执行。返工意见："):
                yield _message(m, run)
            elif kind == "result" and (node, recipient, "delegate_task", None, None) in actions:
                result = json.loads(m["content"]).get("delegation_result", {})
                summary = {k: result[k] for k in ("subtask_id", "status", "success", "feedback") if k in result}
                if summary:
                    yield _message(m, run, json.dumps(summary, ensure_ascii=False, indent=2))


def _requests(run):
    for request in human_requests.list_requests(run, status=None):
        agent, node = request["requesting_agent_id"], request.get("subtask_id")
        key = request["id"]
        question = request["question"]
        if request.get("action_name"):
            question = request["action_name"] + " · " + question
        yield _entry(agent, [_HUMAN], question, request["kind"], request["created_at"],
                     run=run, node=node, identity=key)
        if request["status"] != "PENDING":
            yield _entry(_HUMAN, [agent], request.get("response") or request.get("reason") or request["status"],
                         request["status"], request.get("resolved_at"), run=run, node=node, identity=key + ":reply")


def _reviews(saved, run):
    ends = {(e.get("subtask_id"), e["data"].get("attempt")): e["created_at"]
            for e in saved.get("run_events", ()) if e["event_type"] == "subtask.attempt.finished"}
    nodes = {n["id"]: n for n in saved["nodes"]}
    attempts = [(item["subtask_id"], item.get("attempt"), item.get("result")) for item in saved.get("history", ())]
    attempts.extend((key, nodes.get(key, {}).get("attempt_count"), result)
                    for key, result in saved.get("results", {}).items())
    for key, attempt, result in attempts:
        if not isinstance(result, dict):
            continue
        for field in ("local_verification", "verification", "final_review"):
            review = result if field == "final_review" else result.get(field)
            if isinstance(review, dict) and review.get("feedback"):
                author = nodes.get(key, {}).get("assigned_agent_id") if field == "final_review" else None
                yield _entry(author or "Reviewer", [], review["feedback"], field, ends.get((key, attempt)),
                             run=run, node=key, identity=f"{key}:{attempt}:{field}")


def collect(*, client_host, group_id="", session_id="", include_work=True):
    if not _local_client(client_host):
        raise ValueError("Export from the computer hosting AgentLab.")
    if not (bool(group_id) ^ bool(session_id)):
        raise ValueError("Select a saved conversation first.")
    label, records, children, warnings = _group(group_id) if group_id else _chat(session_id)
    run_ids = []
    for run, origin in children.items():
        try:
            saved = _read_run(run)
            if saved["metadata"].get("group_origin") != origin:
                raise ValueError("Mismatched conversation.")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            warnings.append(f"Linked checkpoint unavailable · {_clean(run)[:8]}")
            continue
        run_ids.append(run)
        for reader in ([_requests, _negotiation, _reviews] if include_work else [_requests]):
            try:
                rows = reader(run) if reader is _requests else reader(saved, run)
                records.extend(rows)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                warnings.append(f"Some {reader.__name__[1:]} records unavailable · {run[:8]}")
    if not records:
        raise ValueError("This conversation has no saved messages.")
    records.sort(key=_time)
    return dict(version=1, conversation_id=group_id or session_id, title=_clean(label),
                exported_at=datetime.now(timezone.utc).isoformat(), run_ids=run_ids,
                include_work=include_work, warnings=warnings, messages=records)


def render(data):
    messages = data["messages"]
    parts = ['''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>AgentLab · Conversation</title>
<style>body{font:15px/1.6 system-ui;color:#20233c;margin:32px auto;padding:0 20px;max-width:840px}
article{border-top:1px solid #e4e7f1;padding:16px 0;break-inside:avoid;overflow-wrap:anywhere}
small{color:#5c6783}b{color:#5240ba}pre{font:inherit;white-space:pre-wrap;margin:6px 0}
h1{margin:0}p{color:#8b520e}</style><main>''',
             f'<small>AGENTLAB · CONVERSATION</small><h1>{escape(data["title"])}</h1>',
             f'<small>{len(messages)} records · {len(data["run_ids"])} runs · {escape(data["exported_at"])}</small>']
    parts.extend(f"<p>{escape(warning)}</p>" for warning in data["warnings"])
    for item in messages:
        who = item["sender"]
        if item["recipients"]:
            who += " → " + ", ".join(item["recipients"])
        meta = " · ".join(filter(None, [item["created_at"], item["kind"], item["subtask_id"], item["run_id"]]))
        parts.append(f'<article><b>{escape(who)}</b><br><small>{escape(meta)}</small>'
                     f'<pre>{escape(item["content"])}</pre></article>')
    return "".join(parts) + "</main></html>"


def export(destination, data):
    with ZipFile(destination, "w", ZIP_DEFLATED) as bundle:
        bundle.writestr("conversation.html", render(data))
        bundle.writestr("conversation.json", json.dumps(data, ensure_ascii=False, indent=2))
