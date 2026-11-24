"""Optional, in-process activity observer for interactive runs."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic


_observer = ContextVar("activity_observer", default=None)
model_call_phase = ContextVar("model_call_phase", default=None)


@contextmanager
def in_model_call_phase(phase):
    token = model_call_phase.set(phase)
    try:
        yield
    finally:
        model_call_phase.reset(token)


@contextmanager
def observe_activity(observer):
    token = _observer.set(observer)
    try:
        yield
    finally:
        _observer.reset(token)


@dataclass(frozen=True)
class ActivityEvent:
    label: str
    key: object = None
    state: str = "notice"
    priority: int = 0
    elapsed: float | None = None
    category: str | None = None


def activity(label, *, key=None, state="notice", priority=0, elapsed=None, category=None):
    observer = _observer.get()
    if observer is not None:
        observer(ActivityEvent(label, key, state, priority, elapsed, category))


@contextmanager
def activity_step(label, *, category=None):
    key = object()
    activity(label, key=key, state="running", priority=20, category=category)
    started = monotonic()
    try:
        yield
    except Exception:
        activity(label, key=key, state="failed", elapsed=monotonic() - started, category=category)
        raise
    else:
        activity(label, key=key, state="succeeded", elapsed=monotonic() - started, category=category)
