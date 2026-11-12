from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from src.hitl.service import (
    ApprovalMismatch,
    ApprovalPending,
    ApprovalRejected,
    ExecutionContext,
    HumanApprovalService,
    action_digest,
)
from src.orchestration.models import Action, ToolResult
from src.sandbox.runner import DockerRunner
from src.tools.files import FileTools
from src.tools.git import GitTools, _safe_git_value, validate_remote_target
from src.tools.web import WebTools


_ACTION_ARGUMENTS = {
    "read_file": ({"path"}, set()),
    "write_file": ({"path", "content"}, set()),
    "update_file": ({"path", "content"}, set()),
    "delete_file": ({"path"}, set()),
    "run_python": ({"path"}, set()),
    "web_search": ({"query"}, {"limit"}),
    "fetch_url": ({"url"}, {"max_chars"}),
    "git_commit": ({"message"}, {"paths"}),
    "git_push": (set(), {"remote", "branch"}),
}
_SENSITIVE_ACTIONS = frozenset({"delete_file", "git_push"})
_IDEMPOTENT_ACTIONS = frozenset({"delete_file", "git_commit", "git_push"})


@dataclass(frozen=True)
class ExecutionOutcome:
    execution_id: str | None
    status: str
    result: ToolResult
    request_id: str | None = None


class ToolExecutor:
    """Validated tool gateway with approval binding and execution idempotency."""

    def __init__(
        self,
        workspace: Path,
        human_service: HumanApprovalService,
        runner=None,
        web=None,
        git=None,
        allowed_tools=None,
        read_only_paths=(),
        bind_git_target=False,
    ):
        self.workspace = Path(workspace).resolve()
        self.human = human_service
        self.runner = runner if runner is not None else DockerRunner()
        self.web = web if web is not None else WebTools()
        self.git = git if git is not None else GitTools(self.workspace)
        self.files = FileTools(
            self.workspace,
            read_only_paths=(self.workspace / "inputs", *read_only_paths),
        )
        self.bind_git_target = bind_git_target
        self.allowed_tools = frozenset(
            _ACTION_ARGUMENTS if allowed_tools is None else allowed_tools
        )

    def request_approval(
        self,
        context: ExecutionContext,
        action: Action,
        question: str | None = None,
    ) -> dict:
        arguments = self._validate_action(action)
        return self.human.request_approval(context, self._approval_action(action, arguments), question)

    def list_requests(self, task_id: str, status: str = "PENDING") -> list[dict]:
        return self.human.list_requests(task_id, status)

    def answer_request(self, task_id: str, request_id: str, answer: str) -> dict:
        return self.human.answer_request(task_id, request_id, answer)

    def decide_approval(
        self,
        task_id: str,
        request_id: str,
        decision: str,
        reason: str | None = None,
    ) -> dict:
        return self.human.decide_approval(task_id, request_id, decision, reason)

    def get_execution(self, execution_id: str) -> dict:
        return self.human.get_execution(execution_id)

    def execute_action(
        self,
        context: ExecutionContext,
        action: Action,
        approval_id: str | None = None,
    ) -> ExecutionOutcome:
        try:
            normalized = self._validate_action(action)
        except ValueError as exc:
            return self._failed(str(exc))

        if context.allowed_tools is not None and action.name not in context.allowed_tools:
            return self._failed(f"Agent 未被授予工具权限：{action.name}")
        if action.name not in self.allowed_tools:
            return self._failed(f"运行时未启用工具：{action.name}")

        try:
            approval_action = self._approval_action(action, normalized)
        except ValueError as exc:
            return self._failed(str(exc))
        if action.name in _SENSITIVE_ACTIONS:
            if approval_id is None:
                request = self.human.request_approval(context, approval_action)
                return ExecutionOutcome(
                    execution_id=None,
                    status="WAITING_APPROVAL",
                    result=ToolResult(False, error="关键动作正在等待人工审批"),
                    request_id=request["id"],
                )
            try:
                self.human.assert_approved(context, approval_action, approval_id)
            except ApprovalPending:
                return ExecutionOutcome(
                    None, "WAITING_APPROVAL",
                    ToolResult(False, error="关键动作仍在等待人工审批"), approval_id,
                )
            except ApprovalRejected as exc:
                return ExecutionOutcome(
                    None, "REJECTED", ToolResult(False, error=str(exc)), approval_id
                )
            except ApprovalMismatch as exc:
                return ExecutionOutcome(
                    None, "MISMATCH", ToolResult(False, error=str(exc)), approval_id
                )

        execution_key = None
        if action.name in _IDEMPOTENT_ACTIONS:
            execution_key = self._execution_key(context, approval_action, approval_id)

        try:
            execution, created = self.human.begin_execution(
                context,
                approval_action,
                request_id=approval_id if action.name in _SENSITIVE_ACTIONS else None,
                execution_key=execution_key,
            )
        except (ApprovalPending, ApprovalRejected, ApprovalMismatch) as exc:
            status = "REJECTED" if isinstance(exc, ApprovalRejected) else "MISMATCH"
            return ExecutionOutcome(None, status, ToolResult(False, error=str(exc)), approval_id)
        except ValueError as exc:
            return self._failed(str(exc))

        if not created:
            if execution["status"] == "RUNNING":
                result = ToolResult(
                    False,
                    error="发现同参数的 RUNNING 执行记录，结果不确定，禁止自动重复执行",
                )
                execution = self.human.finish_execution(execution["id"], "UNKNOWN", result)
                return ExecutionOutcome(
                    execution["id"], "UNKNOWN", result, execution.get("request_id")
                )
            return ExecutionOutcome(
                execution["id"],
                execution["status"],
                self._tool_result(execution.get("result")),
                execution.get("request_id"),
            )

        try:
            result = self._dispatch(action, normalized)
        except (OSError, TypeError, ValueError) as exc:
            result = ToolResult(False, error=str(exc))

        if result.success:
            status = "SUCCEEDED"
        elif result.error.startswith("结果不确定"):
            status = "UNKNOWN"
        else:
            status = "FAILED"
        execution = self.human.finish_execution(execution["id"], status, result)
        return ExecutionOutcome(
            execution["id"], status, result, execution.get("request_id")
        )

    def _approval_action(self, action, arguments):
        if action.name != "git_push" or not self.bind_git_target:
            return action
        _safe_git_value(arguments["remote"], "remote")
        if arguments["branch"] is not None:
            _safe_git_value(arguments["branch"], "branch")
        remote = self.git._run(["remote", "get-url", "--", arguments["remote"]])
        commit = self.git._run(["rev-parse", "--verify", arguments["branch"] or "HEAD"])
        if not remote.success or not commit.success:
            raise ValueError("git_push 需要已配置的远端和有效提交；请先 git_commit")
        validate_remote_target(remote.output)
        return Action(action.name, {**action.arguments, "resolved_remote": remote.output,
                                   "commit_sha": commit.output, "repository": str(self.workspace)})

    def _dispatch(self, action: Action, arguments: dict) -> ToolResult:
        if action.name == "read_file":
            return self.files.read_file(arguments["path"])
        if action.name == "write_file":
            return self.files.write_file(arguments["path"], arguments["content"])
        if action.name == "update_file":
            return self.files.update_file(arguments["path"], arguments["content"])
        if action.name == "delete_file":
            return self.files.delete_file(arguments["path"])
        if action.name == "run_python":
            return self.runner.run_python(self.workspace, arguments["path"])
        if action.name == "web_search":
            return self.web.search(arguments["query"], arguments["limit"])
        if action.name == "fetch_url":
            return self.web.fetch_url(arguments["url"], arguments["max_chars"])
        if action.name == "git_commit":
            return self.git.commit(arguments["message"], arguments["paths"])
        if action.name == "git_push":
            return self.git.push(arguments["remote"], arguments["branch"])
        raise ValueError(f"未知动作：{action.name}")

    def _validate_action(self, action: Action) -> dict:
        if not isinstance(action, Action):
            raise ValueError("action 必须是 Action")
        if action.name not in _ACTION_ARGUMENTS:
            raise ValueError(f"未知动作：{action.name}")
        if not isinstance(action.arguments, dict):
            raise ValueError("动作参数必须是对象")
        required, optional = _ACTION_ARGUMENTS[action.name]
        keys = set(action.arguments)
        missing = required - keys
        extra = keys - required - optional
        if missing:
            raise ValueError(f"动作缺少参数：{sorted(missing)}")
        if extra:
            raise ValueError(f"动作包含未知参数：{sorted(extra)}")
        for key, value in action.arguments.items():
            if not isinstance(value, str):
                raise ValueError(f"动作参数 {key} 必须是字符串")

        arguments = dict(action.arguments)
        if action.name in {"read_file", "write_file", "update_file", "delete_file", "run_python"}:
            arguments["path"] = arguments["path"].strip()
        if action.name == "write_file" or action.name == "update_file":
            pass
        elif action.name == "web_search":
            arguments["limit"] = self._integer(arguments.get("limit", "5"), "limit", 1, 10)
        elif action.name == "fetch_url":
            arguments["max_chars"] = self._integer(
                arguments.get("max_chars", "20000"), "max_chars", 100, 100_000
            )
        elif action.name == "git_commit":
            arguments["paths"] = self._paths(arguments.get("paths", ""))
        elif action.name == "git_push":
            arguments["remote"] = arguments.get("remote", "origin").strip()
            branch = arguments.get("branch")
            arguments["branch"] = branch.strip() if branch is not None and branch.strip() else None
        return arguments

    @staticmethod
    def _integer(value: str, name: str, minimum: int, maximum: int) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} 必须是整数") from None
        if not minimum <= parsed <= maximum:
            raise ValueError(f"{name} 必须在 {minimum} 到 {maximum} 之间")
        return parsed

    @staticmethod
    def _paths(value: str) -> tuple[str, ...]:
        if not value.strip():
            return ()
        if value.lstrip().startswith("["):
            parsed = json.loads(value)
            if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
                raise ValueError("paths 必须是字符串数组")
            return tuple(item for item in parsed if item.strip())
        return tuple(item.strip() for item in value.replace("\n", ",").split(",") if item.strip())

    @staticmethod
    def _execution_key(context: ExecutionContext, action: Action, approval_id: str | None) -> str:
        payload = {
            "task_id": context.task_id,
            "subtask_id": context.subtask_id,
            "agent_id": context.agent_id,
            "attempt": context.attempt,
            "action": action.name,
            "digest": action_digest(action),
            "approval_id": approval_id,
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @staticmethod
    def _failed(error: str) -> ExecutionOutcome:
        return ExecutionOutcome(None, "FAILED", ToolResult(False, error=error))

    @staticmethod
    def _tool_result(record: dict | None) -> ToolResult:
        if not record:
            return ToolResult(False, error="执行记录没有结果")
        return ToolResult(
            bool(record.get("success")),
            output=record.get("output", ""),
            error=record.get("error", ""),
            elapsed=float(record.get("elapsed", 0.0)),
        )
