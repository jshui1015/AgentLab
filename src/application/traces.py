"""Read-only execution details. Checkpoints remain authoritative for task metrics."""
from datetime import datetime
from src.observability.recorder import trace_id, event_id
from src.observability.store import Store
from src.observability.config import options
from src.observability.redaction import attributes

def get_run_trace(run_id):
    from src.application.runs import get_run_workspace, read_run_checkpoint, get_run_metrics
    workspace = get_run_workspace(run_id)
    path = workspace / "observability.sqlite"
    if path.is_symlink():
        raise ValueError("Invalid telemetry database")
    import sqlite3
    result = {"traces": [], "observations": [], "outbox": []}
    if path.is_file():
        try:
            result = Store(path, create=False).read()
        except (sqlite3.Error, ValueError, OSError) as exc:
            result["storage_error"] = type(exc).__name__
    saved = read_run_checkpoint(run_id, allow_missing=True) or {}
    # Repair event display from checkpoint-owned authoritative events, without mutating either DB.
    seen = {o["id"] for o in result["observations"]}
    for event in saved.get("run_events", []):
        identity = event_id(event["id"])
        if identity in seen:
            continue
        allowed = {"attempt","status","request_id","request_type","revision_no",
                   "affected_subtask_ids","execution_phase","resolved_at"}
        result["observations"].append({"id":identity,"trace_id":trace_id(run_id),"parent_id":None,
            "kind":"event","name":event["event_type"],"status":event["data"].get("status","RECORDED"),
            "started_at":datetime.fromisoformat(event["created_at"]).timestamp(),
            "ended_at":datetime.fromisoformat(event["created_at"]).timestamp(),
            "data":attributes({"actor_id":event["actor_id"],"subtask_id":event["subtask_id"],
                              **{k:v for k,v in event["data"].items() if k in allowed}})})
    result["observations"].sort(key=lambda o:o["started_at"])
    generations = [o for o in result["observations"] if o["kind"] == "generation"]
    def tokens(key):
        vals = [o["data"].get(key) for o in generations]
        return {"known":sum(v for v in vals if isinstance(v,int)), "unknown_calls":sum(v is None for v in vals)}
    result.update(run_id=run_id, trace_id=trace_id(run_id), metrics=get_run_metrics(run_id),
                  model_calls=len(generations), input_tokens=tokens("input_tokens"), output_tokens=tokens("output_tokens"),
                  pending_exports=sum(e["exported_at"] is None for e in result["outbox"]),
                  dependencies={n["id"]:n["dependencies"] for n in saved.get("nodes",[])})
    from src.evaluation.validation_summary import summarize
    result["validation_summary"] = summarize(saved.get("results",{}), result["metrics"].get("status","UNKNOWN"))
    from src.observability.timing import breakdown
    result["timing_breakdown"] = breakdown(result["observations"],result["metrics"])
    result["node_states"] = {n["id"]: {"status":n["status"], "attempt":n.get("attempt_count"), "actor_id":n.get("assigned_agent_id")} for n in saved.get("nodes",[])}
    result["errors"] = [o for o in result["observations"] if o["status"] in {"FAILED","INTERRUPTED","UNKNOWN"}]
    cfg = options()
    result["exporter"] = cfg.get("AGENTLAB_TRACE_EXPORTER", "none")
    from urllib.parse import urlsplit, quote
    base = cfg.get("LANGFUSE_BASE_URL","").rstrip("/")
    p = urlsplit(base)
    project = cfg.get("LANGFUSE_PROJECT_ID")
    result["external_url"] = (base + "/project/" + quote(project,safe="") + "/traces/" + result["trace_id"]
        if project and p.scheme in {"http","https"} and p.hostname and not p.username and not p.query and not p.fragment else None)
    return result

def export_run_trace(run_id):
    from src.application.runs import get_run_workspace
    from src.observability.langfuse_sink import export_pending
    path = get_run_workspace(run_id) / "observability.sqlite"
    if not path.is_file():
        return {"status":"unavailable","exported":0}
    return export_pending(path)
