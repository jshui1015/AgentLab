"""Optional, in-process activity observer for interactive runs."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic


_observer = ContextVar("activity_observer", default=None)


@contextmanager
def observe_activity(observer):
    token = _observer.set(observer)
    try:
        yield
    finally:
        _observer.reset(token)


def activity(message):
    observer = _observer.get()
    if observer is not None:
        observer(message)


@contextmanager
def activity_step(label):
    activity(f"开始 · {label}")
    started = monotonic()
    try:
        yield
    except Exception:
        activity(f"失败 · {label} · {monotonic() - started:.1f} 秒")
        raise
    else:
        activity(f"结束 · {label} · {monotonic() - started:.1f} 秒")
