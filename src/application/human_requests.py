"""Run-scoped human requests; decisions persist without resuming or executing."""
import json
from pathlib import Path
import re
import sqlite3

from src.application import runs
from src.hitl.service import HumanApprovalService
from src.hitl.store import ApprovalStore

REQUEST_STATUSES = ("PENDING", "ANSWERED", "APPROVED", "REJECTED")


def approval_database_path(run_id: str) -> Path:
    """Canonical per-run path for both the future tool gateway and these APIs."""
    workspace = runs._workspace(run_id)
    path = workspace / "approval.sqlite"
    # Also guard sidecar symlinks: writes may follow them via SQLite.
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(path) + suffix)
        if candidate.is_symlink() or candidate.resolve().parent != workspace:
            raise ValueError("审批数据库及其附属文件必须位于当前运行目录且不能是符号链接")
    if path.exists() and not path.is_file():
        raise ValueError("审批数据库路径不是文件")
    return path


def _request_id(request_id):
    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ValueError("请求ID必须是32位小写十六进制字符串")


def _service(path, *, read_only):
    return HumanApprovalService(ApprovalStore(path, read_only=read_only, initialize=False))


def list_requests(run_id: str, status: str | None = "PENDING") -> list[dict]:
    if status is not None and (not isinstance(status, str) or status not in REQUEST_STATUSES):
        raise ValueError("无效的请求状态")
    path = approval_database_path(run_id)
    if not path.exists():
        return []  # Old/non-HITL runs must not acquire a new approval database.
    try:
        return _service(path, read_only=True).list_requests(run_id, status)
    except (sqlite3.Error, json.JSONDecodeError) as exc:
        raise ValueError("无法读取审批数据库：文件损坏、结构不完整或不可访问") from exc


def answer_request(run_id: str, request_id: str, answer: str) -> dict:
    _request_id(request_id)
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("澄清回复不能为空")
    path = approval_database_path(run_id)
    try:
        return _service(path, read_only=False).answer_request(run_id, request_id, answer)
    except (sqlite3.Error, json.JSONDecodeError) as exc:
        raise ValueError("无法保存澄清回复：审批数据库损坏、结构不完整或被占用") from exc


def decide_approval(run_id: str, request_id: str, decision: str, reason: str | None = None, *, reuse_safe_tests: bool = False) -> dict:
    _request_id(request_id)
    if not isinstance(decision, str) or decision.lower() not in {"approve", "reject"}:
        raise ValueError("decision 必须是 approve 或 reject")
    if reason is not None and not isinstance(reason, str):
        raise ValueError("reason 必须是字符串或 None")
    path = approval_database_path(run_id)
    effective_reason = reason
    try:
        svc = _service(path, read_only=False)
        if decision.lower() == "approve" and reuse_safe_tests:
            from src.hitl.test_authorization import build_structured_grant, serialize_structured_grant
            req = svc.get_request(run_id, request_id)
            binding = json.loads((req.get("action") or {}).get("runtime_binding") or "{}")
            grant = build_structured_grant(
                task_id=run_id,
                agent_id=req.get("requesting_agent_id"),
                entry=binding.get("entry"),
            )
            encoded = serialize_structured_grant(grant)
            effective_reason = (f"{reason.strip()} {encoded}" if reason and reason.strip() else encoded)
        return svc.decide_approval(run_id, request_id, decision, effective_reason)
    except (sqlite3.Error, json.JSONDecodeError) as exc:
        raise ValueError("无法保存审批决定：审批数据库损坏、结构不完整或被占用") from exc
