"""Best-effort contexts and wrappers. Never catch exceptions from the task body."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import os
import time
import warnings
from uuid import uuid4

from .redaction import attributes, content
from .store import Store

_current = ContextVar("agentlab_trace", default=None)
_parent = ContextVar("agentlab_span", default=None)
_identity = ContextVar("agentlab_actor", default={})
_warned = set()

def safe(callback, default=None):
    try:
        return callback()
    except Exception as exc:
        key = type(exc).__name__
        if key not in _warned:
            _warned.add(key)
            try:
                warnings.warn('Observability unavailable: ' + key, RuntimeWarning)
            except Exception:
                pass
        return default

def trace_id(run_id):
    return hashlib.sha256(("agentlab:" + run_id).encode()).hexdigest()[:32]

def event_id(identity):
    return hashlib.sha256(("event:" + identity).encode()).hexdigest()[:16]

class Observation:
    def __init__(self, kind, name, **data):
        self.ctx = _current.get()
        self.row = None
        if self.ctx:
            self.row = {"id": uuid4().hex[:16], "trace_id": self.ctx["trace_id"],
                        "parent_id": _parent.get(), "kind": kind, "name": name,
                        "status": "RUNNING", "started_at": time.time(), "ended_at": None,
                        "data": attributes({**_identity.get(), **data})}
            safe(lambda: self.ctx["store"].put(self.row))
    def update(self, **data):
        if self.row:
            safe(lambda: self.row['data'].update(attributes(data)))
    def body(self, key, value):
        if self.row:
            safe(lambda: self.row['data'].__setitem__(key, content(value)))

@contextmanager
def span(kind, name, **data):
    obs = Observation(kind, name, **data)
    token = _parent.set(obs.row["id"] if obs.row else _parent.get())
    try:
        yield obs
    except BaseException as exc:
        if obs.row:
            obs.row["status"] = "FAILED"
            obs.update(error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        _parent.reset(token)
        if obs.row:
            if obs.row["status"] == "RUNNING":
                obs.row["status"] = "SUCCEEDED"
            obs.row["ended_at"] = time.time()
            safe(lambda: obs.ctx["store"].put(obs.row))

@contextmanager
def identity(**values):
    token = _identity.set({**_identity.get(), **values})
    try:
        yield
    finally:
        _identity.reset(token)

def status_of(result):
    if isinstance(result, dict):
        return result.get("status") or ("FAILED" if result.get("success") is False else "SUCCEEDED")
    return getattr(result, "status", "SUCCEEDED")

def graph_run(fn):
    @wraps(fn)
    def wrapped(task, settings, *args, **kwargs):
        saved = kwargs.get("saved") or (args[2] if len(args) > 2 else None)
        if saved and (saved.get("timing") or {}).get("finished_at"):
            return fn(task, settings, *args, **kwargs)
        from .config import options
        cfg = safe(lambda: options(task.workspace.parent.parent), {})
        if cfg.get("AGENTLAB_OBSERVABILITY_ENABLED", "true").lower() in {"0", "false", "off"}:
            return fn(task, settings, *args, **kwargs)
        def initialize():
            store = Store(task.workspace / "observability.sqlite")
            saved = kwargs.get("saved") or (args[2] if len(args) > 2 else None)
            origin = kwargs.get("origin") or (saved or {}).get("metadata", {}).get("group_origin") or {}
            tid = trace_id(task.id)
            store.trace(tid, task.id, origin.get("session_id") or origin.get("conversation_id"),
                        origin.get("previous_run_id"))
            store.interrupt_open()
            return {"store": store, "trace_id": tid, "run_id":task.id,
                    "session_id":origin.get("session_id") or origin.get("conversation_id"),
                    "previous_run_id":origin.get("previous_run_id")}
        ctx = safe(initialize)
        if not ctx:
            return fn(task, settings, *args, **kwargs)
        from .redaction import _secrets, _mode
        secrets_token = _secrets.set(tuple(s for s in (
            getattr(settings, "api_key", ""), getattr(settings, "search_api_key", ""),
            cfg.get("LANGFUSE_SECRET_KEY", ""), cfg.get("LANGFUSE_PUBLIC_KEY", "")) if isinstance(s,str)))
        mode_token = _mode.set(cfg.get("AGENTLAB_TRACE_CONTENT", "metadata"))
        token = _current.set(ctx)
        saved = kwargs.get("saved") or (args[2] if len(args) > 2 else None)
        roles = kwargs.get("scenario_roles") or (saved or {}).get("metadata",{}).get("scenario_roles") or {}
        coordinator = next((a for a,p in roles.items() if p.get("role") == "supervisor"), "supervisor")
        identity_token = _identity.set({"actor_id": coordinator, "phase": "planning",
            "run_id":task.id, "session_id":ctx.get("session_id"), "previous_run_id":ctx.get("previous_run_id")})
        try:
            with span("segment", "Graph execution") as obs:
                result = fn(task, settings, *args, **kwargs)
                state = status_of(result)
                obs.row["status"] = state
                if result.get("error"):
                    obs.update(error=result["error"],error_type=result.get("error_kind","TaskExecutionError"))
                safe(lambda: ctx["store"].status(ctx["trace_id"], state))
                return result
        except BaseException:
            safe(lambda: ctx["store"].status(ctx["trace_id"], "FAILED"))
            raise
        finally:
            _current.reset(token)
            _identity.reset(identity_token)
            _secrets.reset(secrets_token)
            _mode.reset(mode_token)
            if cfg.get("AGENTLAB_TRACE_EXPORTER", "none") == "langfuse":
                safe(lambda: __import__('src.observability.langfuse_sink', fromlist=['export_background']).export_background(ctx['store'].path, cfg))
    return wrapped

def negotiation_execution(fn):
    @wraps(fn)
    def wrapped(self, node, *args, **kwargs):
        with identity(actor_id=node.assigned_agent_id, subtask_id=node.id,
                      attempt=node.attempt_count, phase="negotiation"):
            with span("negotiation", node.id):
                return fn(self, node, *args, **kwargs)
    return wrapped

def node_execution(fn):
    @wraps(fn)
    def wrapped(node, *args, **kwargs):
        with identity(actor_id=node.assigned_agent_id, subtask_id=node.id, attempt=node.attempt_count, phase='execution'):
            with span("agent", node.id, dependencies=",".join(node.dependencies)) as obs:
                result = fn(node, *args, **kwargs)
                if obs.row:
                    obs.row["status"] = status_of(result)
                    obs.update(error=result.get("error", ""), feedback=result.get("feedback", ""))
                return result
    return wrapped

def tool_execution(fn):
    @wraps(fn)
    def wrapped(self, context, action, *args, **kwargs):
        with identity(actor_id=context.agent_id, subtask_id=context.subtask_id, attempt=context.attempt):
            with span("tool", action.name) as obs:
                obs.body("arguments", action.arguments)
                # File path is useful metadata, unlike file content.
                obs.update(path=action.arguments.get("path", ""))
                approval_id = kwargs.get("approval_id") or (args[0] if args else None)
                prior = safe(lambda:self.human.store.find_execution_for_request(approval_id)) if approval_id else None
                result = fn(self, context, action, *args, **kwargs)
                obs.update(reused_result=bool(prior and getattr(result,"execution_id",None) == prior.get("id")))
                if obs.row:
                    obs.row["status"] = status_of(result)
                    obs.update(request_id=getattr(result, "request_id", None),
                               execution_id=getattr(result, "execution_id", None),
                               authorization_reused_from=getattr(result,"authorization_reused_from",None))
                    tool = getattr(result, "result", None)
                    if tool:
                        obs.body("output", tool.output)
                        obs.body("error", tool.error)
                        if not tool.success:
                            obs.update(error_type="ToolResultFailure", error=tool.error)
                return result
    return wrapped

def model_request(provider):
    def decorate(fn):
        @wraps(fn)
        def wrapped(self, request, *args, **kwargs):
            with span("generation", provider + " request", provider=provider, model=self.model) as obs:
                try:
                    import json
                    payload = json.loads(request.data)
                    obs.body("input", payload.get("messages"))
                    obs.update(max_tokens=payload.get("max_tokens"), json_mode="response_format" in payload)
                except Exception:
                    pass
                result = fn(self, request, *args, **kwargs)
                if not isinstance(result, dict):
                    if obs.row:
                        obs.row["status"] = "FAILED"
                    return result
                usage = result.get("usage") or {}
                if not isinstance(usage,dict):
                    usage = {}
                obs.update(input_tokens=usage.get("prompt_tokens"), output_tokens=usage.get("completion_tokens"),
                           total_tokens=usage.get("total_tokens"))
                choices = result.get("choices")
                choice = choices[0] if isinstance(choices,list) and choices and isinstance(choices[0],dict) else {}
                message = choice.get("message")
                message = message if isinstance(message,dict) else {}
                obs.update(finish_reason=choice.get("finish_reason"))
                obs.body("output", message.get("content"))
                if obs.row and (choice.get("finish_reason") != "stop" or not message.get("content")):
                    obs.row["status"] = "FAILED"
                    obs.update(error_type="IncompleteModelResponse")
                return result
        return wrapped
    return decorate

def verification_execution(fn):
    @wraps(fn)
    def wrapped(task, client, *args, **kwargs):
        context = kwargs.get("context")
        with identity(actor_id=getattr(context, "agent_id", "verifier"), phase="verification"):
            with span("verification", "Independent verification") as obs:
                result = fn(task, client, *args, **kwargs)
                if obs.row:
                    obs.row["status"] = status_of(result)
                return result
    return wrapped

def record_protocol_failure(response, error, retry):
    with span("protocol_error", "Invalid action response", retry=retry) as obs:
        if obs.row:
            obs.row["status"] = "FAILED"
            obs.update(error_type=type(error).__name__, error=str(error))
            obs.body("response", response)

def protocol_action(fn):
    @wraps(fn)
    def wrapped(self, task, *args, **kwargs):
        with span("protocol", "Parse agent action") as obs:
            action = fn(self, task, *args, **kwargs)
            obs.update(action=action.name)
            return action
    return wrapped

def record_event(event):
    ctx = _current.get()
    if not ctx:
        return
    def write():
        # Use the original ID, timestamp, and small metadata. No chat bodies.
        from datetime import datetime
        allowed = {"attempt", "status", "request_id", "request_type", "revision_no",
                   "affected_subtask_ids", "execution_phase", "resolved_at"}
        data = {k: v for k, v in event["data"].items() if k in allowed}
        row = {"id": event_id(event["id"]), "trace_id": ctx["trace_id"], "parent_id": None,
               "kind": "event", "name": event["event_type"],
               "status": event["data"].get("status", "RECORDED"),
               "started_at": datetime.fromisoformat(event["created_at"]).timestamp(),
               "data": attributes({"actor_id": event["actor_id"], "subtask_id": event["subtask_id"],
                                   "run_id":ctx["run_id"], "session_id":ctx.get("session_id"), **data})}
        row["ended_at"] = row["started_at"]
        ctx["store"].put(row)
    safe(write)
