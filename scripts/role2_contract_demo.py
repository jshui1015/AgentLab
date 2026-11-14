from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action
from src.tools.executor import ToolExecutor


def run_git(arguments, cwd):
    result = subprocess.run(
        ["git", *arguments], cwd=cwd, capture_output=True,
        text=True, encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    return result.stdout.strip()


def remote_refs(remote, branch):
    result = subprocess.run(
        ["git", "ls-remote", "--heads", str(remote), branch],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def outcome_record(name, outcome, **extra):
    record = {
        "scenario": name,
        "status": outcome.status,
        "request_id": outcome.request_id,
        "execution_id": outcome.execution_id,
        "tool_success": outcome.result.success,
        "tool_output": outcome.result.output,
        "tool_error": outcome.result.error,
    }
    record.update(extra)
    return record


def main() -> int:
    output_path = Path(sys.argv[1]) if len(sys.argv) > 1 else PROJECT_ROOT / "runs" / "role2-contract-demo.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    evidence = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "pre-integration contract demo",
        "provider": "none (no HKGAI call)",
        "scenarios": [],
    }

    with tempfile.TemporaryDirectory(prefix="agentlab-role2-demo-") as directory:
        base = Path(directory)
        repo = base / "repo"
        remote = base / "remote.git"
        repo.mkdir()
        run_git(["init"], repo)
        run_git(["config", "user.name", "AgentLab Role2 Demo"], repo)
        run_git(["config", "user.email", "role2@example.invalid"], repo)
        (repo / "demo.md").write_text("role2 approval demo\n", encoding="utf-8")
        run_git(["add", "demo.md"], repo)
        run_git(["commit", "-m", "initial demo commit"], repo)
        branch = run_git(["branch", "--show-current"], repo)

        run_git(["init", "--bare", str(remote)], base)
        run_git(["remote", "add", "origin", str(remote)], repo)

        service = HumanApprovalService(ApprovalStore(base / "approval.sqlite"))
        executor = ToolExecutor(repo, service)
        context = ExecutionContext(
            task_id="role2-contract-demo",
            agent_id="coder",
            subtask_id="push-demo",
            attempt=1,
        )
        action = Action("git_push", {"remote": "origin", "branch": branch})

        pending = executor.execute_action(context, action)
        evidence["scenarios"].append(outcome_record(
            "pending_approval", pending,
            remote_refs_before_decision=remote_refs(remote, branch),
        ))

        rejection_action = Action("git_push", {"remote": "origin", "branch": "rejected-branch"})
        rejection_pending = executor.execute_action(context, rejection_action)
        rejected_request = executor.decide_approval(
            context.task_id, rejection_pending.request_id, "reject", "demo rejection"
        )
        rejected = executor.execute_action(
            context, rejection_action, approval_id=rejection_pending.request_id
        )
        evidence["scenarios"].append(outcome_record(
            "reject_never_executes", rejected,
            approval_status=rejected_request["status"],
            reason=rejected_request["reason"],
            rejected_branch_refs=remote_refs(remote, "rejected-branch"),
        ))

        approved_request = executor.decide_approval(
            context.task_id, pending.request_id, "approve", "demo approval"
        )
        approved = executor.execute_action(context, action, approval_id=pending.request_id)
        evidence["scenarios"].append(outcome_record(
            "approve_executes_once", approved,
            approval_status=approved_request["status"],
            remote_refs_after_approval=remote_refs(remote, branch),
        ))

        repeated = executor.execute_action(context, action, approval_id=pending.request_id)
        evidence["scenarios"].append(outcome_record(
            "repeat_same_approval_reuses_execution", repeated,
            same_execution_id=(repeated.execution_id == approved.execution_id),
            remote_refs_after_repeat=remote_refs(remote, branch),
        ))

        changed = Action("git_push", {"remote": "origin", "branch": "changed-branch"})
        mismatch = executor.execute_action(context, changed, approval_id=pending.request_id)
        evidence["scenarios"].append(outcome_record(
            "changed_parameter_is_mismatch", mismatch,
            changed_branch_refs=remote_refs(remote, "changed-branch"),
        ))

        if approved.execution_id:
            evidence["approved_execution_record"] = executor.get_execution(approved.execution_id)

    evidence["all_passed"] = (
        evidence["scenarios"][0]["status"] == "WAITING_APPROVAL"
        and evidence["scenarios"][1]["status"] == "REJECTED"
        and evidence["scenarios"][2]["status"] == "SUCCEEDED"
        and evidence["scenarios"][3]["status"] == "SUCCEEDED"
        and evidence["scenarios"][3]["same_execution_id"] is True
        and evidence["scenarios"][4]["status"] == "MISMATCH"
    )
    output_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "all_passed": evidence["all_passed"],
        "output": str(output_path),
        "request_id": evidence["scenarios"][0]["request_id"],
        "execution_id": evidence["scenarios"][2]["execution_id"],
    }, ensure_ascii=False, indent=2))
    return 0 if evidence["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
