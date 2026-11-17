# Human request and approval CLI

> English counterpart of [the source document](../docs/human-requests.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

requests, answer, approve and reject call role 2 HumanApprovalService directly. They query/save decisions without executing tools, resuming tasks or calling a model. Graph reads decisions on resume and records human.resolved; CLI does not dual-write event databases. The UI may chain decision saving and resume.

## Usage

```bash
# 默认只列出 PENDING 请求
python -m src.cli.app requests --run-id <运行ID>

# 查看全部或指定状态
python -m src.cli.app requests --run-id <运行ID> --status ALL
python -m src.cli.app requests --run-id <运行ID> --status APPROVED

# 回复澄清请求
python -m src.cli.app answer --run-id <运行ID> --request-id <请求ID> --text "使用 Markdown"

# 批准或拒绝审批请求；两者均可记录原因
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID> --reason "已核对目标和参数"
python -m src.cli.app reject --run-id <运行ID> --request-id <请求ID> --reason "保留原文件"
```

Run/request IDs are 32 lowercase hexadecimal characters. Lists show type, question, node, Agent, attempt, state and proposed action/arguments/target. No matching requests returns 0; argument/run/request/database errors return 2.

answer accepts clarification only; approve/reject accept approval only. Requests must belong to the selected run. Repeating the same answer/decision/reason returns the existing record; conflicting answers, decisions or changed reasons are rejected.

## Per-run database

```text
runs/<运行ID>/
├── checkpoint.sqlite
├── approval.sqlite
└── graph.json
```

Application API in src/application/human_requests.py:

```python
list_requests(run_id, status="PENDING")  # status=None 表示全部
answer_request(run_id, request_id, answer)
decide_approval(run_id, request_id, decision, reason=None)
approval_database_path(run_id)
```

Run directories must already exist. Querying a legacy run without an approval database returns an empty list without creating one. Decisions/answers fail explicitly when it is missing. Corrupt databases are not silently replaced/repaired.

Tool integrations use the same path:

```python
from src.application.human_requests import approval_database_path
from src.hitl.service import HumanApprovalService
from src.hitl.store import ApprovalStore

# run_id 为运行时已分配的总任务 ID，且 runs/<run_id>/ 已存在。
human = HumanApprovalService(ApprovalStore(approval_database_path(run_id)))
```

There is no fallback/migration from the historical shared runs/approval.sqlite. ExecutionContext.task_id is the total run ID; node identity is subtask_id.

The application rejects escaped paths and symlinks for the database/WAL/SHM/journal. This is trusted local human access, not multi-user authentication. Do not expose unauthenticated network approval endpoints or let models invoke approval commands.

## Read-only queries and durable decisions

ApprovalStore adds optional arguments without changing defaults:
- read_only=True: no initialization. Copy a stable database and WAL into a temporary folder and query the copy, avoiding sidecar creation in the run directory. Retry boundedly if files change; fail explicitly without a stable snapshot.
- initialize=False: open existing state without creating directories/database/tables or changing journal mode. CLI decisions use this mode and existing transactional ownership/idempotency checks.

Plain mode=ro may still create WAL sidecars, hence temporary snapshots. Committed active-WAL requests are visible; uncommitted transactions are not.

## Graph boundary

```bash
python -m src.cli.app status --run-id <运行ID>
python -m src.cli.app resume --run-id <运行ID>
```

Coder ToolExecutor can pause on real requests and resume the original action after a decision. See [Graph HITL](graph-hitl.md). Agent/node/attempt remain fixed. Changed arguments or actual Git targets need new approval; UNKNOWN or interrupted handlers cannot replay. The clarification backend and answer are available; proactive clarification is covered separately in [Coder clarification](coder-clarification.md), rather than the historical initial tool increment.

## Tests

```bash
python -m unittest discover -s tests -p test_human_requests.py -v
python -m unittest discover -s tests -v
```

Real SQLite/HumanApprovalService/ToolExecutor, mocked Git and no real model/remote. Covers no query-directory changes, active WAL, ownership/type checks, idempotency/conflicts, approval not executing tools and a later gateway execution occurring once.
