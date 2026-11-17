# Graph tools and human approval workflow

> English counterpart of [the source document](../docs/graph-hitl.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Coder, local verification and final Verifier share controlled Python execution. Default risk review triggers approval; all requires approval for every execution. Human waits do not end the attempt.

Dynamic Graph Coder uses role 2 ToolExecutor. Added actions include update_file, delete_file, web_search, fetch_url, git_commit and git_push. Arguments remain strings; extra fields are rejected. Models cannot supply approval IDs, identities or attempts.

## Run and decide

Start a project-local task JSON:

```bash
python -m src.cli.app run --task <项目内任务.json> --max-revisions 1
```

Sensitive actions create requests, set node/run to WAITING_APPROVAL and exit normally (code 0) after saving a safe checkpoint.

```bash
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID>
# 或拒绝：
python -m src.cli.app reject --run-id <运行ID> --request-id <请求ID> --reason "拒绝原因"
python -m src.cli.app resume --run-id <运行ID>
```

Decisions only persist; resume continues:
- PENDING: reuse the request and wait without asking the model for another action.
- APPROVED: pass original Action/request_id to ToolExecutor, validate/execute, return the real result.
- REJECTED: do not execute; return the reason as a failed tool result so the Agent can adapt.
- MISMATCH: old approval cannot execute; request fresh approval for current action/actual Git target.
- UNKNOWN: stop for review, phase unknown:<node-ID>, no automatic resume.

## Durable continuation

continuations stores Agent history, last tool result, step count, pending Action/request_id, trusted ExecutionContext and persistent workspace. Resume skips renegotiation and retains node/attempt. Waiting/repeated resume neither consumes attempts nor replays completed tools.

Coder workspaces are per task/node/attempt, with hashed path components preventing injection while preserving original IDs in records. Inputs are copied only initially and cannot be modified. WorkspaceManager publishes verified artifacts with digests; downstream gets only declared valid dependencies.

The loop is orchestration/tool_loop.py. Legacy single-Agent/fixed-team loops reject unsupported new tools rather than accidentally dispatching them as Python. Verifier retains file review/testing only, not search/delete/Git.

Only an explicit saved wait is safely continuable. Interruption during tool handling retains handler:<node-ID> and prohibits replay. External effects may occur before results persist: exactly-once is not guaranteed in that uncertainty window. Recovery requires the same code, directory and compatible settings.

## Git repositories and remotes

Each Coder attempt has its own repository, never the project's history. Metadata is in sibling repository.git, excluded from Docker. Host Git explicitly targets it, avoiding parent-repo fallback and generated hooks.

```dotenv
AGENTLAB_GIT_REMOTE=<SSH或HTTPS仓库地址，或本地bare仓库绝对路径>
```

The trusted remote may be SSH/HTTPS or an absolute local bare repository. Default empty means no origin; push returns a tool error without remote writes. HTTP(S) URLs cannot contain credentials. New runs persist the remote in checkpoint metadata; resume does not reconfigure existing repositories from changed environment settings.

Push approval binds action arguments plus repository path, resolved remote and commit SHA. Changes require reapproval; nodes/attempts cannot share approvals. The backend persists and reuses execution records. Nodes do not share Git metadata or private files; keep one Git workflow in one Coder node to avoid unrelated histories. Handoff remains declared artifacts.

## Tests and evidence

```bash
python -m unittest discover -s tests -p test_graph_hitl.py -v
python -m unittest discover -s tests -v
```

Independent processes with real CLI/Graph/service/local bare Git and deterministic model responses cover pause/exit/approve/resume, one push, pending/reject, remote change, UNKNOWN, handler interruption and metadata isolation.

Real HKGAI run 58aa7ba9d1df4685b4cbc72ad8a2dc73 requested push approval, then pushed once to a local bare repository under runs after CLI approval. A later duplicate push was rejected; the reason returned to the Agent, which completed local/final verification. SUCCEEDED, 3 nodes each once. Terminal resume retained one push execution and unchanged remote refs.

[Evidence](../docs/evidence/graph-hitl-cli.json) is local Git, not GitHub or a formal course score. Proactive clarification was outside that historical action increment; it is now documented separately in [Coder clarification](coder-clarification.md).

[Runtime policy](runtime-approval-policy.md) now also approves write_file overwrite, update_file and git_commit. Git commonly pauses first for commit then separately for push; historical push-only evidence does not imply one request today.
