# Role 2 handoff: tools, sandbox and human approval

> Archived English counterpart of [the source](../../docs/archive/role2-tools-sandbox-approval.md), reviewed 2026-11-18. The original dates, version claims, figures and command examples are historical, not present-day guarantees.
> [English index](../README.md) · [Current architecture](../architecture.md) · [Archive index](README.md).

Historical branch `role2-tools-sandbox-hitl`, delivered before Nov 13. This records the isolated tool/API contract before Graph/CLI integration. Later end-to-end integration is documented in [Graph HITL](../graph-hitl.md) and [runtime approval policy](../runtime-approval-policy.md).

## Original delivery and demo

Private Agent workspaces and artifact handoff; read/write/update/delete files; Docker Python; web search and page fetch; Git commit/push; SQLite clarification/approval; action+argument+attempt-bound decisions; one approval per execution; interrupted `RUNNING` becomes `UNKNOWN` rather than auto-replay. The original handoff cited 21 role-specific tests, 115 full-suite tests and a four-scenario contract demo. The demo showed `WAITING_APPROVAL`, `REJECTED`, `SUCCEEDED`, result reuse by execution ID and `MISMATCH`. Those counts belong to that revision.

```powershell
python scripts\role2_contract_demo.py C:\path\to\role2-contract-demo.json
```

At the time, autonomous HKGAI choice, safe Graph pause/checkpoint/resume, CLI request controls and real end-to-end acceptance remained integration work. The original example used shared `runs/approval.sqlite`; current runs use per-run approval databases.

## Graph-facing interfaces

The early import/context/executor example and returned fields (`execution_id`, `status`, `result`, `request_id`) are preserved verbatim:

```python
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.tools.executor import ToolExecutor

human = HumanApprovalService(ApprovalStore("runs/approval.sqlite"))
executor = ToolExecutor(agent_work_dir, human)

context = ExecutionContext(
    task_id="task-id",
    agent_id="coder",
    subtask_id="subtask-id",
    attempt=1,
)

outcome = executor.execute_action(context, action, approval_id=None)
```

```text
execution_id
status
result
request_id
```

```python
ToolExecutor.execute_action(context, action, approval_id=None)
```

`SUCCEEDED` proceeds; `FAILED` returns a tool error/rework signal; `WAITING_APPROVAL` saves the Graph checkpoint; `REJECTED` returns the rejection without executing; `MISMATCH` creates a fresh request for the changed operation; `UNKNOWN` stops for human review. The saved action/request are resumed, not replaced with a new model decision:

```json
{
  "task_status": "WAITING_APPROVAL",
  "request_id": "审批请求 ID",
  "action": "git_push",
  "attempt": 1
}
```

```python
executor.execute_action(context, action, approval_id=saved_request_id)
```

## Approval API and permissions

```python
request = human.request_approval(context, action, question=None)
requests = human.list_requests(task_id, status="PENDING")
request = human.answer_request(task_id, request_id, answer)
request = human.decide_approval(task_id, request_id, "approve", reason=None)
request = human.decide_approval(task_id, request_id, "reject", reason="原因")
```

```text
澄清：PENDING -> ANSWERED
审批：PENDING -> APPROVED / REJECTED
执行：RUNNING -> SUCCEEDED / FAILED / UNKNOWN
```

Repeated identical decisions are idempotent; conflicting decisions fail. Original action arguments: read_file(path), write_file(path,content), update_file(path,content), delete_file(path), run_python(path), web_search(query,optional limit), fetch_url(url,optional max_chars), git_commit(message,optional paths), git_push(optional remote/branch). Path lists could be JSON string arrays or comma-separated in the original contract. Initial approval list included file modification/deletion, commit and push; the later runtime policy also covers write_file overwrite and Python execution snapshots.

## Safety and evidence

Only normalized workspace-relative files; no absolute, parent traversal or drive paths. Historical file suffixes were .md/.txt/.py, and inputs read-only. Each Agent/node/attempt had a distinct workspace. Published artifact digests and invalidated versions prevented stale handoff. Request binding included task/node/Agent/attempt/action/argument digest, changed targets invalidated old approval, one approval produced one execution. Unknown external state was never replayed. Private/credential/network targets were blocked before approval.

```powershell
python -m unittest tests.test_file_tools tests.test_hitl tests.test_workspace tests.test_executor tests.test_web_git -v
```

```powershell
python -m unittest discover -s tests -v
```

`docs/evidence/role2-contract-demo.json` holds original request/execution IDs, statuses, remote references and records. Specialist tests exercised file controls, HITL store, workspace isolation, executor idempotency and web/Git. At the handoff, remaining integration included model action prompts/parsing, Graph waiting/recovery, CLI controls and real HKGAI demonstrations; the historical checklist deliberately left those items open. Do not treat them as today's incomplete list.
