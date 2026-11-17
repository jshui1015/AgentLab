# One-time, narrowly scoped permission requests

> English counterpart of [the source document](one-action-permissions.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

fetch_url permissions are default-allowed, requestable or forbidden. Reuse WAITING_APPROVAL → approve/reject → resume without new commands/actions. Approval permits only this action for the original task/node/Agent/attempt/phase, without modifying long-term AgentProfile or allowed_tools.

## Task configuration

Optional task JSON fragment:

```json
"permission_policy": {
  "fetch_url": {
    "requestable_domains": ["docs.python.org"],
    "reason": "核对官方文档，网页正文逐次批准"
  }
}
```

The user supplies this policy; code validates and checkpoints it. Agent actions and web content cannot define it. Resume uses the saved policy, not edits to the original JSON.

For configured tasks, remove fetch_url from Coder default tools but retain web_search etc. An ordinary fetch_url can request access only for listed public domains. Match exact hosts, not implicit subdomains; reject IPs, wildcards, scheme, port or path in domain entries. Only default HTTP/HTTPS ports. Unconfigured tasks retain original networking behavior.

| Class | Handling |
| --- | --- |
| Default allowed | Existing tool grant, then sensitive-action policy |
| Requestable | Only this task's Coder in coder phase, fetch_url on listed public domains; one approval |
| Forbidden | Other role/task/phase/domain, private network, URL credentials, escaped paths or unsupported privileges; reject |

No requestable isolation-disable, credential-read or private-network privilege exists; approval cannot bypass hard restrictions.

## Exact binding

Executor-generated permission_binding binds task_id/subtask_id/agent_id/attempt, phase, workspace, tool, normalized URL, actual max_chars, reason, requestable domain list, uses=1 and redirect_scope=exact-url. URL includes path/query; this is not ongoing domain access.

execute_action/request_approval share argument/hard-limit/permission checks. Changed target/parameters/attempt/phase/policy invalidates the old grant. A still-requestable action gets a new request; a now-forbidden target fails without requesting. If sensitive-action approval also applies, one request carries both runtime_binding and permission_binding; both must match.

Consume through existing execution records. Reusing the request returns its result without another fetch; a new action needs a new grant even for the same URL. RUNNING becomes UNKNOWN and stops. Rejection returns the reason to the original Coder, which may use search snippets. Pending resumes reuse the request and add no tool steps/calls/attempts.

## Network hard limits

Check DNS before approval and on resume. Restricted transport disables environment proxies, validates every final connection address and connects only to verified public IPs while retaining HTTP Host, TLS SNI and certificate checks, avoiding DNS rebinding after precheck. No Fake-IP exception applies here.

Every redirect must normalize to the exact approved URL; changed path/query/host/scheme is blocked before the target receives a request. Another public URL requires a new model action and approval. Corporate proxy/Fake-IP environments may not support restricted fetching; do not weaken checks to resume. Other tasks retain original network behavior.

## CLI

```bash
python -m src.cli.app run --task tasks/restricted_fetch.json --max-revisions 0
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID>
# 或 reject --run-id <运行ID> --request-id <请求ID> --reason "请使用搜索摘要"
python -m src.cli.app resume --run-id <运行ID>
```

requests shows Agent/tool/URL/reason/task/node/attempt/phase and one-action scope. Decisions only save; resume executes.

## Acceptance

```bash
python scripts/permission_acceptance.py
python -m unittest tests.test_permission_policy -v
python -m unittest discover -s tests -v
```

Controlled model responses and fake network tools count calls; CLI/Graph/SQLite/executor/cross-process recovery are real. This is not real HKGAI/public-network acceptance. [Evidence](../docs/evidence/one-action-permissions.json).

Cross-process cases: approve → one fetch; reject → zero and search-summary fallback; URL change → new request; tampered attempt → identity rejection; policy revocation; private target → no request; private/same-host cross-path redirects blocked. Terminal resume adds no fetch or timing changes. Unit cases also cover new attempts, argument/identity/phase changes, unchanged long-term grants, new same-URL actions, UNKNOWN, DNS rebinding, disabled proxies and dual constraints.

Historical results: 10 specialist tests including 8 cross-process scenario groups; 291 full-suite tests passed. Rejected/revoked/stale approvals have no execution records; fresh approved actions have one. Out-of-scope redirect execution fails and forbidden targets receive no request.
