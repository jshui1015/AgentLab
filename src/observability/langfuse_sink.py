"""Optional acknowledged OTLP/protobuf export to Langfuse. No task-thread network."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Lock
from urllib.parse import urlsplit

from .config import options
from .store import Store

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="trace-export")
_lock = Lock()
_active = set()

def export_pending(path, config=None):
    cfg = config if config is not None else options()
    if cfg.get("AGENTLAB_TRACE_EXPORTER", "none") != "langfuse":
        return {"status": "disabled", "exported": 0}
    store = Store(path, create=False)
    rows = store.pending(100)
    if not rows:
        return {"status": "idle", "exported": 0}
    try:
        url = cfg.get("LANGFUSE_BASE_URL", "").rstrip("/")
        parsed = urlsplit(url)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment
                or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1"})):
            raise ValueError("Set a secure LANGFUSE_BASE_URL (HTTP allowed only on localhost)")
        public, secret = cfg.get("LANGFUSE_PUBLIC_KEY"), cfg.get("LANGFUSE_SECRET_KEY")
        if not public or not secret:
            raise ValueError("Missing Langfuse credentials")
        # Native OpenTelemetry export allows replaying fixed span IDs and original timestamps.
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import ReadableSpan
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.trace import SpanContext, TraceFlags, Status, StatusCode
        from opentelemetry.sdk.trace.export import SpanExportResult
        authorization = base64.b64encode((public + ":" + secret).encode()).decode()
        exporter = OTLPSpanExporter(endpoint=url + "/api/public/otel/v1/traces",
            headers={"Authorization": "Basic " + authorization, "x-langfuse-ingestion-version": "4"},
            timeout=3)
        spans = []
        for row in rows:
            attrs = {"langfuse.observation.type": row["kind"] if row["kind"] in {"generation","agent","tool","event"} else "span",
                     "agentlab.kind": row["kind"], "agentlab.status": row["status"]}
            data = row["data"]
            for key,value in data.items():
                if value is not None:
                    attrs["langfuse.observation.metadata." + key] = json.dumps(value,ensure_ascii=False) if isinstance(value,(dict,list)) else str(value)
            attrs["langfuse.trace.name"] = "AgentLab task"
            for key in ("run_id","previous_run_id"):
                if data.get(key):
                    attrs["langfuse.trace.metadata." + key] = str(data[key])
            if data.get("session_id"):
                attrs["session.id"] = str(data["session_id"])
            if row["kind"] == "generation":
                attrs["langfuse.observation.model.name"] = data.get("model", "unknown")
                usage = {k: data[v] for k,v in (("input","input_tokens"),("output","output_tokens"),
                                                ("total","total_tokens")) if data.get(v) is not None}
                if usage:
                    attrs["langfuse.observation.usage_details"] = json.dumps(usage)
            for k in ("input", "output"):
                if isinstance(data.get(k), dict) and "text" in data[k]:
                    attrs["langfuse.observation." + k] = data[k]["text"]
            context = SpanContext(int(row["trace_id"],16), int(row["id"],16),
                                  is_remote=False, trace_flags=TraceFlags(1))
            parent = (SpanContext(int(row["trace_id"],16), int(row["parent_id"],16),
                                  is_remote=False, trace_flags=TraceFlags(1)) if row["parent_id"] else None)
            spans.append(ReadableSpan(name=row["name"], context=context, parent=parent,
                resource=Resource.create({"service.name":"agentlab"}),
                attributes=attrs, start_time=int(row["started_at"] * 1e9),
                end_time=int(row["ended_at"] * 1e9),
                status=Status(StatusCode.ERROR if row["status"] in {"FAILED","UNKNOWN","INTERRUPTED"}
                              else StatusCode.UNSET)))
        try:
            result = exporter.export(spans)
        finally:
            exporter.shutdown()
        if result != SpanExportResult.SUCCESS:
            raise RuntimeError("OTLP export did not receive a successful acknowledgement")
        store.exported([r["id"] for r in rows])
        return {"status": "sent", "exported": len(rows)}
    except Exception as exc:
        # Do not persist exception text that may include endpoints or authentication headers.
        message = "Export failed: " + type(exc).__name__
        store.exported([r["id"] for r in rows], message)
        return {"status": "pending", "exported": 0, "error": message}

def export_background(path, config=None):
    with _lock:
        if str(path) in _active:
            return
        _active.add(str(path))
    def work():
        try:
            return export_pending(path, config)
        finally:
            with _lock:
                _active.discard(str(path))
    _pool.submit(work)
