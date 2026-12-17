"""Read-only team activity and verified delivery exports."""
from collections import Counter
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import sqlite3
from zipfile import ZipFile, ZIP_DEFLATED

from src.application import runs
from src.application.workspace import _file
from src.evaluation.validation_summary import verified
from src.orchestration.artifacts import artifact_paths

TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED"}
EVENTS = {
    "task.started": "Started", "task.finished": "Finished", "run.resumed": "Resumed",
    "subtask.attempt.started": "Working", "subtask.attempt.finished": "Attempt finished",
    "human.requested": "Input requested", "human.resolved": "Input received",
    "conversation.paused": "Paused", "conversation.resumed": "Resumed",
    "revision.started": "Revision", "subtask.delegated": "Delegated",
}


def _usage(root):
    """Read counts only, even when large prompts are retained in telemetry."""
    db = root / "observability.sqlite"
    if db.is_symlink() or not db.is_file():
        return {}
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.2)) as connection:
            rows = connection.execute("""
                SELECT json_extract(data,'$.actor_id'), COUNT(*),
                       SUM(json_extract(data,'$.input_tokens')), SUM(json_extract(data,'$.output_tokens')),
                       COUNT(json_extract(data,'$.input_tokens')), COUNT(json_extract(data,'$.output_tokens'))
                FROM observations WHERE kind='generation' GROUP BY 1
            """)
            return {actor or "Unassigned": (count, incoming if ni == count else None,
                                            outgoing if no == count else None)
                    for actor, count, incoming, outgoing, ni, no in rows}
    except sqlite3.Error:
        return {}


def team_data(saved, usage):
    events = []
    agents = {}
    started = None
    for event in saved.get("run_events", ()):
        kind = event["event_type"]
        if kind not in EVENTS:
            continue
        actor = event.get("actor_id") or "Coordinator"
        agents.setdefault(actor, [])
        when = datetime.fromisoformat(event["created_at"])
        if started is None:
            started = when
        data = event.get("data") or {}
        events.append(dict(seconds=max(0, (when - started).total_seconds()), actor=actor,
                           node=event.get("subtask_id") or "", action=EVENTS[kind],
                           status=data.get("status") or "", attempt=data.get("attempt") or data.get("revision_no")))
    nodes = saved.get("nodes", [])
    for node in nodes:
        agents.setdefault(node.get("assigned_agent_id") or "Unassigned", []).append(node)
    for actor in usage:
        agents.setdefault(actor, [])
    counts = Counter(n["status"] for n in nodes)
    return dict(agents=agents, events=events, usage=usage, total=len(nodes), done=counts["SUCCEEDED"])


def review(run_id):
    root = runs.get_run_workspace(run_id)
    saved = runs.read_run_checkpoint(run_id, allow_missing=True) or {}
    return team_data(saved, _usage(root)), saved


def export_zip(destination, root, snapshot, saved, report):
    """Include only final, declared files matching the verification-time bytes."""
    if not verified(snapshot):
        raise ValueError("Files require a passed delivery verification.")
    task = saved["metadata"]["task"]
    names = task.get("output_files") or []
    if not names or set(names).intersection(task.get("input_files") or ()):
        raise ValueError("No separate output manifest.")
    artifact_paths(names)
    hashes = snapshot.get("output_sha256")
    if hashes is None:
        # Older checkpoints can still have the independent reviewer's exact output.
        candidates = [r["verified_artifacts"] for r in saved.get("results", {}).values()
                      if isinstance(r, dict) and r.get("success") and r.get("verified_artifacts")]
        complete = [files for files in candidates if set(names) <= files.keys()]
        if not complete or any(files != complete[0] for files in complete[1:]):
            raise ValueError("No unambiguous verification snapshot.")
        hashes = {name: sha256(content.encode()).hexdigest() for name, content in complete[0].items()
                  if isinstance(content, str)}
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        archive.writestr("report.html", report)
        for name in names:
            path = _file(root, root, name)
            if path is None:
                raise ValueError("Missing or unsafe output.")
            content = path.read_bytes()
            if hashes.get(name) != sha256(content).hexdigest():
                raise ValueError("Output changed or no verification fingerprint is available.")
            archive.writestr("outputs/" + name, content)
