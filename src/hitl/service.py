from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from src.hitl.store import ApprovalStore
from src.orchestration.models import Action, ToolResult, utc_now


class ApprovalError(ValueError):
    pass


class ApprovalPending(ApprovalError):
    pass


class ApprovalRejected(ApprovalError):
    pass


class ApprovalMismatch(ApprovalError):
    pass


@dataclass(frozen=True)
class ExecutionContext:
    task_id: str
    agent_id: str
    subtask_id: str | None = None
    attempt: int = 1
    allowed_tools: tuple[str, ...] | None = None

    def __post_init__(self):
        for value, label in ((self.task_id, "task_id"), (self.agent_id, "agent_id")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{label} 必须是非空字符串")
        if self.subtask_id is not None and (
            not isinstance(self.subtask_id, str) or not self.subtask_id.strip()
        ):
            raise ValueError("subtask_id 必须是非空字符串或 None")
        if type(self.attempt) is not int or self.attempt < 1:
            raise ValueError("attempt 必须是正整数")
        if self.allowed_tools is not None:
            object.__setattr__(self, "allowed_tools", tuple(self.allowed_tools))


def action_digest(action: Action) -> str:
    if not isinstance(action, Action):
        raise ValueError("action 必须是 Action")
    if not isinstance(action.name, str) or not action.name.strip():
        raise ValueError("action 名称必须是非空字符串")
    if not isinstance(action.arguments, dict):
        raise ValueError("action 参数必须是对象")
    encoded = json.dumps(
        {"name": action.name, "arguments": action.arguments},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _target(action: Action) -> str:
    target_keys = ("path", "url", "repo", "remote", "branch", "target")
    selected = {key: action.arguments[key] for key in target_keys if key in action.arguments}
    return json.dumps(selected or action.arguments, ensure_ascii=False, sort_keys=True)


class HumanApprovalService:
    """Application service for clarification, approvals, and execution records."""

    def __init__(self, store: ApprovalStore | str | Any):
        self.store = store if isinstance(store, ApprovalStore) else ApprovalStore(store)

    def request_clarification(
        self,
        context: ExecutionContext,
        question: str,
    ) -> dict:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("澄清问题必须是非空字符串")
        record = {
            "id": uuid4().hex,
            "task_id": context.task_id,
            "subtask_id": context.subtask_id,
            "requesting_agent_id": context.agent_id,
            "attempt": context.attempt,
            "kind": "clarification",
            "question": question.strip(),
            "action_name": None,
            "action_json": None,
            "action_digest": None,
            "target": None,
            "status": "PENDING",
            "response": None,
            "reason": None,
            "created_at": utc_now(),
            "resolved_at": None,
        }
        return self.store.create_request(record)

    def request_approval(
        self,
        context: ExecutionContext,
        action: Action,
        question: str | None = None,
    ) -> dict:
        digest = action_digest(action)
        existing = self.store.find_pending_approval(
            context.task_id,
            context.subtask_id,
            context.agent_id,
            context.attempt,
            action.name,
            digest,
        )
        if existing is not None:
            return existing
        if question is None:
            question = f"是否批准执行 {action.name}？参数：{_target(action)}"
        if not isinstance(question, str) or not question.strip():
            raise ValueError("审批问题必须是非空字符串")
        record = {
            "id": uuid4().hex,
            "task_id": context.task_id,
            "subtask_id": context.subtask_id,
            "requesting_agent_id": context.agent_id,
            "attempt": context.attempt,
            "kind": "approval",
            "question": question.strip(),
            "action_name": action.name,
            "action_json": json.dumps(action.arguments, ensure_ascii=False, sort_keys=True),
            "action_digest": digest,
            "target": _target(action),
            "status": "PENDING",
            "response": None,
            "reason": None,
            "created_at": utc_now(),
            "resolved_at": None,
        }
        return self.store.create_request(record)

    def list_requests(self, task_id: str, status: str = "PENDING") -> list[dict]:
        if status not in {None, "PENDING", "ANSWERED", "APPROVED", "REJECTED"}:
            raise ValueError("无效的请求状态")
        return self.store.list_requests(task_id, status)

    def get_request(self, task_id: str, request_id: str) -> dict:
        return self.store.get_request(task_id, request_id)

    def answer_request(self, task_id: str, request_id: str, answer: str) -> dict:
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("澄清回复不能为空")
        answer = answer.strip()
        return self.store.resolve_request(
            task_id, request_id, "clarification", "ANSWERED", answer, None, utc_now()
        )

    def decide_approval(
        self,
        task_id: str,
        request_id: str,
        decision: str,
        reason: str | None = None,
    ) -> dict:
        if not isinstance(decision, str) or decision.lower() not in {"approve", "reject"}:
            raise ValueError("decision 必须是 approve 或 reject")
        if reason is not None and not isinstance(reason, str):
            raise ValueError("reason 必须是字符串或 None")
        status = "APPROVED" if decision.lower() == "approve" else "REJECTED"
        return self.store.resolve_request(
            task_id,
            request_id,
            "approval",
            status,
            decision.lower(),
            reason.strip() if reason and reason.strip() else None,
            utc_now(),
        )

    def assert_approved(
        self,
        context: ExecutionContext,
        action: Action,
        request_id: str,
    ) -> dict:
        request = self.get_request(context.task_id, request_id)
        if request["kind"] != "approval":
            raise ApprovalMismatch("指定请求不是审批请求")
        expected_context = (
            request["task_id"], request["subtask_id"], request["requesting_agent_id"],
            request["attempt"], request["action_name"], request["action_digest"],
        )
        actual_context = (
            context.task_id, context.subtask_id, context.agent_id,
            context.attempt, action.name, action_digest(action),
        )
        if expected_context != actual_context:
            raise ApprovalMismatch("动作、参数、目标或执行轮次已变化，必须重新审批")
        if request["status"] == "PENDING":
            raise ApprovalPending("审批仍在等待中")
        if request["status"] == "REJECTED":
            raise ApprovalRejected(request.get("reason") or "审批已被拒绝")
        if request["status"] != "APPROVED":
            raise ApprovalMismatch("审批状态无效")
        return request

    def begin_execution(
        self,
        context: ExecutionContext,
        action: Action,
        request_id: str | None = None,
        execution_key: str | None = None,
    ) -> tuple[dict, bool]:
        if request_id is not None:
            self.assert_approved(context, action, request_id)
        record = {
            "id": uuid4().hex,
            "execution_key": execution_key,
            "request_id": request_id,
            "task_id": context.task_id,
            "subtask_id": context.subtask_id,
            "agent_id": context.agent_id,
            "attempt": context.attempt,
            "action_name": action.name,
            "action_digest": action_digest(action),
            "created_at": utc_now(),
        }
        return self.store.begin_execution(record)

    def finish_execution(
        self,
        execution_id: str,
        status: str,
        result: ToolResult,
    ) -> dict:
        if not isinstance(result, ToolResult):
            raise ValueError("result 必须是 ToolResult")
        return self.store.finish_execution(
            execution_id,
            status,
            {
                "success": result.success,
                "output": result.output,
                "error": result.error,
                "elapsed": result.elapsed,
            },
            utc_now(),
        )

    def get_execution(self, execution_id: str) -> dict:
        return self.store.get_execution(execution_id)
