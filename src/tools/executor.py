from __future__ import annotations

from src.observability.recorder import tool_execution

import hashlib
import json
import re
from copy import copy
from dataclasses import dataclass, replace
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
from src.sandbox.runner import DockerRunner, missing_dependency
from src.tools.files import FileTools
from src.tools.git import GitTools, _safe_git_value, validate_remote_target
from src.tools.web import WebTools
from src.tools.approval_policy import inspect_action
from src.orchestration.activity import activity
from src.tools.permission_policy import validate_permission_policy, permission_scope, bind_permission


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
_IDEMPOTENT_ACTIONS = frozenset({"write_file", "update_file", "delete_file", "git_commit", "git_push", "run_python"})


@dataclass(frozen=True)
class ExecutionOutcome:
    execution_id: str | None
    status: str
    result: ToolResult
    request_id: str | None = None
    runtime_binding: str | None = None
    authorization_reused_from: str | None = None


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
        writable_outputs=(),
        execution_phase="coder",
        permission_policy=None,
        permission_task_id=None,
        dependency_recovery=None,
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
        self.writable_outputs = tuple(writable_outputs)
        self.execution_phase = execution_phase
        self.permission_policy = validate_permission_policy(permission_policy if permission_policy is not None else {})
        self.permission_task_id = permission_task_id
        self.dependency_recovery = dependency_recovery
        self.bind_git_target = bind_git_target
        self.allowed_tools = frozenset(
            _ACTION_ARGUMENTS if allowed_tools is None else allowed_tools
        )

    def python_writable_outputs(self, entry):
        from src.sandbox.execution_snapshot import is_python_read_only_output, is_test_entry

        if is_test_entry(entry):
            return ()
        return tuple(path for path in self.writable_outputs if not is_python_read_only_output(path))

    def request_approval(
        self,
        context: ExecutionContext,
        action: Action,
        question: str | None = None,
    ) -> dict:
        self._execution_context = context
        arguments = self._validate_action(action)
        permission = self._check_permission(context, action, arguments)
        findings = []
        bound, required = self._bound_action(action, arguments, permission, review_findings=findings)
        if not required and action.name not in {"write_file", "run_python"}:
            raise ValueError("当前动作无需审批")
        return self.human.request_approval(context, bound, self._approval_question(bound, question, findings))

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

    def execute_action(self, context, action, approval_id=None, **options):
        recovery = self.dependency_recovery
        if action.name != "run_python" or recovery is None:
            return self._execute_action(context, action, approval_id, **options)
        with recovery.lock:
            self.runner = copy(self.runner)
            self.runner.image = recovery.state["image"]
            outcome = self._execute_action(context, action, approval_id, **options)
            failure = missing_dependency(outcome.result, action.arguments.get("path"), self.runner)
            if outcome.status != "FAILED" or not failure:
                return outcome
            try:
                if not recovery.supplement(failure, self.workspace):
                    return outcome
            except ValueError as exc:
                return replace(outcome, status="DEPENDENCY_BLOCKED",
                               result=replace(outcome.result, error=str(exc)))
            recovery.state["supplement"].update(
                previous_execution_id=outcome.execution_id, previous_request_id=outcome.request_id,
            )
            activity(f"Python dependency prepared · {failure['module']} · retrying {failure['script']}")
            self.runner = copy(self.runner)
            self.runner.image = recovery.state["image"]
            # The old approval was bound to the old image. The normal execution
            # path determines approval again for the replacement snapshot.
            return self._execute_action(context, action, **options)

    @tool_execution
    def _execute_action(
        self,
        context: ExecutionContext,
        action: Action,
        approval_id: str | None = None,
        *,
        revise_verifier_tests: bool = False,
        authored_test_paths: frozenset[str] = frozenset(),
        draft_digest: str | None = None,
        retest_sequence: int | None = None,
    ) -> ExecutionOutcome:
        self._execution_context = replace(context,allowed_tools=tuple(sorted(self.allowed_tools & set(context.allowed_tools if context.allowed_tools is not None else self.allowed_tools))))
        reused_authorization = None
        try:
            normalized = self._validate_action(action)
            if retest_sequence is not None:
                from src.sandbox.execution_snapshot import is_test_entry
                if (type(retest_sequence) is not int or retest_sequence not in (1,2)
                        or action.name!='run_python' or not is_test_entry(normalized.get('path',''))):
                    return self._failed('Only a read-only test entry permits bounded runtime retest sequence 1 or 2')
        except ValueError as exc:
            return self._failed(str(exc))

        try:
            permission = self._check_permission(context, action, normalized)
            if action.name=='run_python':
                from src.sandbox.execution_snapshot import is_test_entry
                from src.evaluation.test_preconditions import inspect as inspect_preconditions,feedback
                if is_test_entry(normalized['path']):
                    issues=inspect_preconditions(self.files,normalized['path'])
                    if issues:return ExecutionOutcome(None,'REVISE_TEST',ToolResult(False,error=feedback(issues)))
            if approval_id is not None:
                request = self.human.get_request(context.task_id, approval_id)
                stored = request.get("action") or {}
                original = {k:v for k,v in stored.items() if k not in {"runtime_binding", "permission_binding", "resolved_remote", "commit_sha", "repository"}}
                recorded = self.human.store.find_execution_for_request(approval_id)
                binding = json.loads(stored["runtime_binding"]) if "runtime_binding" in stored else {}
                if binding.get("workspace", str(self.workspace)) != str(self.workspace):
                    return ExecutionOutcome(None, "MISMATCH", ToolResult(False, error="工作区已变化"), approval_id)
                current_permission = bind_permission(action, permission).arguments.get("permission_binding")
                if stored.get("permission_binding") != current_permission:
                    return ExecutionOutcome(None, "MISMATCH", ToolResult(False, error="单次权限范围或策略已变化"), approval_id)
                if recorded is not None and original == action.arguments:
                    self.human.assert_approved(context, Action(action.name, stored), approval_id)
                    if retest_sequence is not None:
                        expected_key=self._execution_key(context,Action(action.name,stored),approval_id)+':defect-retest:'+str(retest_sequence)
                        if recorded.get('execution_key')!=expected_key:
                            return ExecutionOutcome(None,'MISMATCH',ToolResult(False,error='Approval already belongs to another execution sequence; request a fresh decision or use an eligible read-only snapshot grant'),approval_id)
                    if recorded["status"] == "RUNNING":
                        result = ToolResult(False, error="执行结果不确定，禁止自动重跑")
                        self.human.finish_execution(recorded["id"], "UNKNOWN", result)
                        return ExecutionOutcome(recorded["id"], "UNKNOWN", result, approval_id)
                    return ExecutionOutcome(recorded["id"], recorded["status"], self._tool_result(recorded.get("result")),
                                            approval_id, stored.get("runtime_binding"))
            findings = []
            approval_action, requires_approval = self._bound_action(action, normalized, permission, review_findings=findings)
            draft_update = False
            if (approval_id is None and permission is None
                    and self.execution_phase == "coder" and draft_digest is not None
                    and action.name in {"write_file", "update_file"}):
                binding = json.loads(approval_action.arguments["runtime_binding"])
                draft_update = binding["old_sha256"] == draft_digest
                if draft_update:
                    requires_approval = False
            if approval_id is not None:
                requires_approval = True
        except (ApprovalPending, ApprovalRejected, ApprovalMismatch) as exc:
            status = "REJECTED" if isinstance(exc, ApprovalRejected) else "WAITING_APPROVAL" if isinstance(exc, ApprovalPending) else "MISMATCH"
            return ExecutionOutcome(None, status, ToolResult(False, error=str(exc)), approval_id)
        except (OSError, ValueError) as exc:
            return self._failed(str(exc))
        if requires_approval and approval_id is None and action.name == 'run_python' and permission is None:
            from src.hitl.test_authorization import find_grant
            reused_authorization = find_grant(
                self.human, context, json.loads(approval_action.arguments['runtime_binding']), findings=findings
            )
            if reused_authorization:
                requires_approval = False
        if requires_approval:
            if approval_id is None:
                if action.name == "run_python" and permission is None and retest_sequence is None and not self.python_writable_outputs(normalized["path"]):
                    prior = self.human.store.find_successful_approved_execution(
                        context.task_id, context.subtask_id, context.agent_id, context.attempt,
                        action_digest(approval_action),
                    )
                    if prior:
                        self.human.assert_approved(context, approval_action, prior["request_id"])
                        return ExecutionOutcome(prior["id"], "SUCCEEDED", self._tool_result(prior["result"]),
                                                prior["request_id"], approval_action.arguments["runtime_binding"])
                test_findings_only = findings and all(
                    (revise_verifier_tests and reason.startswith("verification_tests/"))
                    or reason.partition("：")[0] in authored_test_paths
                    for reason in findings
                )
                if action.name == "run_python" and permission is None and test_findings_only:
                    return ExecutionOutcome(None, "REVISE_TEST", ToolResult(
                        False, error="请改写验收脚本后再运行：" + "；".join(findings)
                        + "。用 read_file 核对实现结构和依赖，通过公开接口运行独立行为测试。"
                    ))
                request = self.human.request_approval(context, approval_action, self._approval_question(approval_action, findings=findings))
                return ExecutionOutcome(
                    execution_id=None,
                    status="WAITING_APPROVAL",
                    result=ToolResult(False, error="This action is awaiting approval."),
                    request_id=request["id"],
                )
            try:
                self.human.assert_approved(context, approval_action, approval_id)
            except ApprovalPending:
                return ExecutionOutcome(
                    None, "WAITING_APPROVAL",
                    ToolResult(False, error="This action is still awaiting approval."), approval_id,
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
        if action.name in _IDEMPOTENT_ACTIONS or permission is not None:
            execution_key = self._execution_key(context, approval_action, approval_id)
            if retest_sequence is not None:
                # Each planned repeat executes once; resuming that same repeat
                # still reuses its result and never replays an uncertain run.
                execution_key += ':defect-retest:' + str(retest_sequence)

        try:
            execution, created = self.human.begin_execution(
                context,
                approval_action,
                request_id=approval_id if requires_approval else None,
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
                approval_action.arguments.get("runtime_binding"),
            )

        if reused_authorization:
            self.human.store.record_authorization_reuse(execution['id'],reused_authorization)
        activity_key = ("tool", execution["id"])
        label = None
        try:
            if requires_approval or draft_update or reused_authorization:
                permission = self._check_permission(context, action, normalized)
                current, _ = self._bound_action(action, normalized, permission)
                if action_digest(current) != action_digest(approval_action):
                    result = ToolResult(False, error="实际目标在执行前变化，需要重新审批")
                    self.human.finish_execution(execution["id"], "FAILED", result)
                    return ExecutionOutcome(execution["id"], "MISMATCH", result, approval_id)
            if action.name == "run_python":
                self._approved_python_binding=approval_action.arguments["runtime_binding"]
            self._approved_permission = permission
            description = {
                "read_file": "Reading file", "write_file": "Writing file",
                "update_file": "Updating file", "delete_file": "Deleting file",
                "run_python": "Running Python", "web_search": "Searching the web",
                "fetch_url": "Retrieving a source", "git_commit": "Creating a Git commit",
                "git_push": "Pushing Git changes",
            }.get(action.name, action.name)
            label = f"{context.agent_id} · {description}"
            if action.name in {"read_file", "write_file", "update_file", "delete_file", "run_python"}:
                label += f" · {normalized['path']}"
            activity(label, key=activity_key, state="running", priority=30)
            result = self._dispatch(action, normalized)
        except (OSError, TypeError, ValueError) as exc:
            result = ToolResult(False, error=str(exc))
        if label is not None:
            activity(label, key=activity_key, state="succeeded" if result.success else "failed",
                     elapsed=result.elapsed)

        if result.error == "执行快照在登记后变化，需要重新审批":
            self.human.finish_execution(execution["id"], "FAILED", result)
            return ExecutionOutcome(execution["id"], "MISMATCH", result, approval_id)
        if result.success:
            status = "SUCCEEDED"
        elif result.error.startswith("结果不确定"):
            status = "UNKNOWN"
        else:
            status = "FAILED"
        execution = self.human.finish_execution(execution["id"], status, result)
        return ExecutionOutcome(
            execution["id"], status, result, execution.get("request_id"),
            approval_action.arguments.get("runtime_binding"), reused_authorization,
        )

    def _check_permission(self, context, action, arguments):
        if action.name in {"read_file", "write_file", "update_file", "delete_file", "run_python"}:
            target = self.files.resolve_path(arguments["path"])
            self.files._check_extension(target)
            if action.name in {"write_file", "update_file", "delete_file"}:
                self.files._ensure_writable(target)
        if action.name == "fetch_url":
            WebTools._validate_url(arguments["url"])
        return permission_scope(self, context, action, arguments)

    def _bound_action(self, action, arguments, permission, *, review_findings=None):
        bound, required = inspect_action(self, action, arguments, review_findings=review_findings)
        return bind_permission(bound, permission), required or permission is not None

    @staticmethod
    def _approval_question(action, question=None, findings=()):
        scope = action.arguments.get("permission_binding")
        if scope is None:
            if action.name == "run_python":
                summary = question or f"This Python execution requires approval for {action.arguments['path']}."
                if findings:
                    summary += "\n\nReview findings:\n" + "\n".join(f"- {finding}" for finding in findings)
                if json.loads(action.arguments.get('runtime_binding','{}')).get('reuse_scope'):
                    summary += "\n\nApproval scope: allow this exact read-only test snapshot to run again within this task for this Agent. Changes to code, entry, permissions, sandbox or image require a new decision."
                return summary
            return question
        scope = json.loads(scope)
        return (f"一次性权限申请：{scope['tool']} {scope['target']}；原因：{scope['reason']}。"
                f"仅限任务 {scope['task_id']}、子任务 {scope['subtask_id']}、Agent {scope['agent_id']}、"
                f"轮次 {scope['attempt']}、阶段 {scope['phase']} 的当前一个动作，不修改长期权限。"
                + ("同时核对动作运行时审批约束。" if "runtime_binding" in action.arguments else "")
                + (question or ""))

    def _approval_action(self, action, arguments):
        return inspect_action(self, action, arguments)[0]

    def _push_approval_action(self, action, arguments):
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
            from src.sandbox.execution_snapshot import ExecutionSnapshot
            snapshot = ExecutionSnapshot(
                self.workspace, arguments["path"], self.runner, self.python_writable_outputs(arguments["path"]),
                context=self._execution_context, phase=self.execution_phase,
            )
            try:
                expected=json.loads(self._approved_python_binding)
                if snapshot.binding!=expected:
                    return ToolResult(False,error="执行快照在登记后变化，需要重新审批")
                from src.evaluation.test_preconditions import inspect as inspect_preconditions,feedback
                from src.sandbox.execution_snapshot import is_test_entry
                if is_test_entry(arguments['path']):
                    issues=inspect_preconditions(FileTools(snapshot.root),arguments['path'])
                    if issues:return ToolResult(False,error=feedback(issues))
                return snapshot.execute(self.runner)
            finally:
                snapshot.close()
        if action.name == "web_search":
            query = arguments["query"]
            if re.search(r"\bsite:hkust\.edu\.hk\b", query, re.I):
                return self.web.search_hkust_news(query, arguments["limit"])
            if isinstance(self.web, WebTools):
                return self.web.search_relevant(query, arguments["limit"])
            return self.web.search(query, arguments["limit"])
        if action.name == "fetch_url":
            if self._approved_permission is not None:
                return self.web.fetch_url(self._approved_permission["target"], arguments["max_chars"],
                                          approved_url=self._approved_permission["target"])
            if isinstance(self.web, WebTools):
                return self.web.fetch_for_research(arguments["url"], arguments["max_chars"])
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
            discovered_links=tuple(record.get("discovered_links", ())),
        )
