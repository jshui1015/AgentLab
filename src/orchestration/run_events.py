"""Checkpoint-owned events and clocks. Counts remain scheduler-owned."""
from datetime import datetime, timezone
import time
from threading import RLock

from src.orchestration.models import RunEvent, to_record
from src.orchestration.activity import activity


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def seconds(start, end):
    return max(0.0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())


class RunClock:
    def __init__(self, task_id, saved=None, *, coordinator="supervisor"):
        self._lock = RLock()
        self.task_id = task_id
        self.coordinator = coordinator
        self.events = list((saved or {}).get("run_events", []))
        self.seq = max((e["seq"] for e in self.events), default=0)
        self.timing = dict(saved["timing"]) if saved and isinstance(saved.get("timing"), dict) else None
        self.process_start = time.monotonic()
        self.base = self.timing["active_elapsed_seconds"] if self.timing else 0.0
        if saved is None:
            self.timing = {"started_at": utc_now(), "finished_at": None,
                           "active_elapsed_seconds": 0.0, "human_wait_elapsed_seconds": 0.0,
                           "total_elapsed_seconds": None}
            self.emit("task.started", created_at=self.timing["started_at"])
        elif saved:
            resumed={e['data']['message_id'] for e in self.events if e['event_type']=='conversation.resumed'}
            for event in list(self.events):
                if event['event_type']=='conversation.paused' and event['data']['message_id'] not in resumed:
                    self.emit('conversation.resumed',data={'message_id':event['data']['message_id']})

    def emit(self, event_type, node=None, data=None, created_at=None, *, actor_id=None, subtask_id=None):
        with self._lock:
            self.seq += 1
            event = RunEvent(self.task_id, event_type,
                             actor_id or (node.assigned_agent_id if node else self.coordinator),
                             subtask_id=subtask_id if subtask_id is not None else node.id if node else None,
                             data=data or {}, seq=self.seq, created_at=created_at or utc_now())
            self.events.append(to_record(event))
        from src.observability.recorder import record_event
        record_event(to_record(event))
        key = ("subtask", event.subtask_id)
        label = f"{event.actor_id} · {event.subtask_id}"
        if event_type == "subtask.attempt.started":
            activity(label, key=key, state="running", priority=10)
        elif event_type == "subtask.attempt.finished":
            states = {"SUCCEEDED": "succeeded", "FAILED": "failed", "CANCELLED": "cancelled"}
            activity(label, key=key, state=states.get(event.data["status"], "notice"))
        elif event_type == "human.requested":
            request_type = event.data.get("request_type")
            prompt = "Approval required" if request_type == "approval" else "Answer required"
            activity(f"{prompt} · {label}", key=key, state="waiting")
        elif event_type == "revision.started":
            activity(f"Starting revision {event.data['revision_no']}")

    def paused(self, message_ids, node=None):
        known={e['data']['message_id'] for e in self.events if e['event_type']=='conversation.paused'}
        for identity in message_ids:
            if identity not in known:self.emit('conversation.paused',node,data={'message_id':identity})

    def requested(self, node, result):
        self.paused(result.get('continuation',{}).get('conversation_pause_ids',()),node)
        request_id = result.get("request_id")
        if request_id and not any(e["event_type"] == "human.requested" and e["data"]["request_id"] == request_id for e in self.events):
            self.emit("human.requested", node, {"request_id": request_id,
                "request_type": "clarification" if result["status"] == "WAITING_HUMAN" else "approval",
                "status": "PENDING", "attempt": node.attempt_count,
                "execution_phase": result.get("continuation", {}).get("stage", "coder")},
                actor_id=result.get("approval_actor_id", node.assigned_agent_id))

    def resolve(self, store):
        if store is None or not (store.path.parent / "approval.sqlite").is_file():
            return
        from src.hitl.service import HumanApprovalService
        from src.hitl.store import ApprovalStore
        service = HumanApprovalService(ApprovalStore(store.path.parent / "approval.sqlite", read_only=True, initialize=False))
        resolved = {e["data"]["request_id"] for e in self.events if e["event_type"] == "human.resolved"}
        for event in list(self.events):
            if event["event_type"] != "human.requested" or event["data"]["request_id"] in resolved:
                continue
            data = event["data"]
            request = service.get_request(self.task_id, data["request_id"])
            if (request["kind"] != data["request_type"] or request["subtask_id"] != event["subtask_id"]
                    or request["requesting_agent_id"] != event["actor_id"] or request["attempt"] != data["attempt"]):
                raise ValueError("人工请求与运行事件身份不匹配")
            if request["status"] in {"ANSWERED", "APPROVED", "REJECTED"}:
                self.emit("human.resolved", data={**data, "status": request["status"],
                    "resolved_at": request["resolved_at"]}, created_at=request["resolved_at"],
                    actor_id=event["actor_id"], subtask_id=event["subtask_id"])
                resolved.add(data["request_id"])

    def finish(self, status):
        if not self.timing or self.timing["finished_at"]:
            return
        self.timing["active_elapsed_seconds"] = self.base + max(0, time.monotonic() - self.process_start)
        self.timing["status"] = status
        self.timing["finished_at"] = utc_now()
        self.timing["total_elapsed_seconds"] = seconds(self.timing["started_at"], self.timing["finished_at"])
        self.emit("task.finished", data={"status": status}, created_at=self.timing["finished_at"])

    def snapshot(self):
        if not self.timing:
            return {"run_events": list(self.events), "timing": None}
        timing = dict(self.timing)
        if not timing["finished_at"]:
            timing["active_elapsed_seconds"] = self.base + max(0, time.monotonic() - self.process_start)
        timing.update(wait_metrics(self.events, timing["finished_at"] or utc_now()))
        return {"run_events": list(self.events), "timing": timing}


def wait_metrics(events, now):
    """Wall time waiting on one or more people, plus additive per-request time."""
    from src.observability.timing import interval_seconds
    ends = {}
    for event in events:
        kind, data = event["event_type"], event["data"]
        if kind == "human.resolved":
            ends["request", data["request_id"]] = data.get("resolved_at") or event["created_at"]
        elif kind == "conversation.resumed":
            ends["pause", data["message_id"]] = event["created_at"]
    intervals = []
    cumulative = 0.0
    for event in events:
        kind, data = event["event_type"], event["data"]
        if kind == "human.requested":
            key = ("request", data["request_id"])
        elif kind == "conversation.paused":
            key = ("pause", data["message_id"])
        else:
            continue
        start = event["created_at"]
        duration = seconds(start, ends.get(key, now))
        if key[0] == "request":
            cumulative += duration
        offset = (datetime.fromisoformat(start) - datetime.fromisoformat(now)).total_seconds()
        intervals.append((offset, offset + duration))
    return {"human_wait_elapsed_seconds": interval_seconds(intervals),
            "human_request_seconds_sum": cumulative}
