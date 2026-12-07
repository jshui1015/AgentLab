from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from uuid import uuid4


def new_id() -> str:
    return uuid4().hex


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING_HUMAN = "WAITING_HUMAN"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    WAITING_DEPENDENCY = "WAITING_DEPENDENCY"
    NEEDS_REVISION = "NEEDS_REVISION"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


@dataclass
class Task:
    # Keep the original positional arguments and defaults compatible.
    goal: str
    workspace: Path
    name: str = "ad_hoc"
    input_files: tuple[str, ...] = ()
    output_files: tuple[str, ...] = ()
    validator: str = ""
    id: str = field(default_factory=new_id)
    status: str = TaskStatus.PENDING.value
    conversation_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    permission_policy: dict = field(default_factory=dict)
    memory_mode: str = "off"
    planning: dict | None = None
    behavior_check: str | None = None
    python_dependencies: dict | None = None
    original_user_request: str = ""
    clarifications: tuple[dict, ...] = ()
    requirement_tracking: bool = False
    requirement_ledger: tuple[dict, ...] = ()
    browser_checks: dict | None = None
    feature_entries: tuple[dict, ...] | None = None


@dataclass(frozen=True)
class Action:
    name: str
    arguments: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    success: bool
    output: str = ""
    error: str = ""
    elapsed: float = 0.0
    discovered_links: tuple[str, ...] = ()


@dataclass(frozen=True)
class AgentProfile:
    id: str
    role: str
    capabilities: tuple[str, ...] = ()
    allowed_tools: tuple[str, ...] = ()


@dataclass
class SubTask:
    task_id: str
    goal: str
    acceptance_criteria: tuple[str, ...]
    id: str = field(default_factory=new_id)
    assigned_agent_id: str | None = None
    parent_subtask_id: str | None = None
    dependencies: tuple[str, ...] = ()
    status: str = TaskStatus.PENDING.value
    attempt_count: int = 0
    max_attempts: int = 2
    delegation_depth: int = 0
    input_files: tuple[str, ...] = ()
    output_files: tuple[str, ...] = ()


@dataclass(frozen=True)
class Conversation:
    member_ids: tuple[str, ...]
    kind: str = "group"
    id: str = field(default_factory=new_id)

    def __post_init__(self):
        if self.kind not in {"direct", "group"}:
            raise ValueError("kind must be direct or group")
        if len(set(self.member_ids)) != len(self.member_ids) or len(self.member_ids) < 2:
            raise ValueError("conversation needs at least two unique members")
        if self.kind == "direct" and len(self.member_ids) != 2:
            raise ValueError("direct conversation needs exactly two members")


@dataclass(frozen=True)
class Message:
    conversation_id: str
    sender_id: str
    recipient_ids: tuple[str, ...]
    content: str
    kind: str = "text"
    task_id: str | None = None
    subtask_id: str | None = None
    artifact_ids: tuple[str, ...] = ()
    id: str = field(default_factory=new_id)
    created_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class Artifact:
    task_id: str
    owner_agent_id: str
    relative_path: str
    subtask_id: str | None = None
    id: str = field(default_factory=new_id)


@dataclass(frozen=True)
class VerificationResult:
    task_id: str
    verifier_id: str
    passed: bool
    feedback: str
    subtask_id: str | None = None
    score: float | None = None
    evidence_artifact_ids: tuple[str, ...] = ()
    id: str = field(default_factory=new_id)
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self):
        if self.score is not None and not 0 <= self.score <= 1:
            raise ValueError("score must be between 0 and 1")


@dataclass(frozen=True)
class HumanRequest:
    task_id: str
    requesting_agent_id: str
    question: str
    kind: str = "clarification"
    subtask_id: str | None = None
    action: Action | None = None
    status: str = "PENDING"
    response: str | None = None
    id: str = field(default_factory=new_id)
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self):
        if self.kind not in {"clarification", "approval"}:
            raise ValueError("invalid human request kind")
        if self.kind == "approval" and self.action is None:
            raise ValueError("approval must identify its proposed action")
        if self.status not in {"PENDING", "ANSWERED", "APPROVED", "REJECTED"}:
            raise ValueError("invalid human request status")


@dataclass(frozen=True)
class RunEvent:
    task_id: str
    event_type: str
    actor_id: str
    subtask_id: str | None = None
    data: dict = field(default_factory=dict)
    id: str = field(default_factory=new_id)
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    seq: int = 0


def to_record(value) -> dict:
    """Serialize a protocol dataclass into a JSON-compatible record."""
    def convert(item):
        if isinstance(item, Enum):
            return item.value
        if isinstance(item, Path):
            return str(item)
        if isinstance(item, dict):
            return {key: convert(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [convert(child) for child in item]
        return item
    return convert(asdict(value))
