# Role 1 handoff: protocol, scheduling and collaboration

> Archived English counterpart of [the source](../../docs/archive/role1-handoff.md), reviewed 2026-11-18. The original dates, version claims, figures and command examples are historical, not present-day guarantees.
> [English index](../README.md) · [Current architecture](../architecture.md) · [Archive index](README.md).

Prepared 2026-11-05 for the Nov 6–20 project period. This handoff describes the early running prototype and how roles 2–4 should integrate; the historical default model was HKGAI. Do not read its sequential scheduling or absent requirements-file statements as current facts.

## Delivered foundation

Shared Task/SubTask/AgentProfile/Conversation/Message/Artifact/VerificationResult/HumanRequest/RunEvent models; a registry; sender-validated routing with direct and group conversations, explicit recipients, deduplication and visible history; dynamic plans validated for IDs, capability, dependency and cycles; negotiation (accept, reject, help, message and delegate); bounded delegation/revision; SQLite state for messages, rounds, decisions, results and safe recovery. Directed real-HKGAI integration exercised six branches. The historical chain was task → Supervisor plan → graph checks → negotiation → handler → Verifier → success or bounded rework. It was sequential at that date.

## Early setup and entrypoints

The original assumed Anaconda and Docker Desktop and used local teacher gateway credentials. These commands and env examples are preserved for reproducibility, not recommended as the current installation procedure; see [current setup](../ui-cli-user-guide.md).

```powershell
conda activate agentlab
Set-Location D:\hkust\NLP\agentlab
python --version
docker run --rm python:3.13-slim python -c "print('sandbox ok')"
```

```dotenv
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=<本地填写>
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

```powershell
# 离线模型闭环；涉及执行时仍需 Docker
python -m src.cli.main --agent json-mock

# 自动测试，不调用真实模型 API；部分测试需要 Docker
python -m unittest discover -s tests -v

# 正式协作入口：真实 HKGAI，消耗额度并执行 Docker
python -m src.cli.graph --task tasks/word_count.json --max-revisions 1

# 把下面占位符替换成上次打印的 32 位运行 ID
python -m src.cli.graph --resume <运行ID>

# 显式联网集成测试，消耗额度
python -m src.cli.verify_hkgai --max-requests 48
```

The original graph entry used one task/run, not a permanent team chat. Resume used the saved run ID without overriding task or revision budget. Terminal failures were not automatically retried. `verify_hkgai` could incur paid requests.

## Interfaces and decisions

Import shared dataclasses from `src.orchestration.models`; `to_record()` serializes but does not validate untrusted input. Handler selection used the assigned Agent ID, not the execution role string. The expected handler success/feedback record and Verifier revision result were:

```python
def handler(node, dependency_results):
    # node 是 SubTask；输入主要为直接依赖结果。
    # 执行成功必须显式返回 bool，不能返回字符串 "true"。
    return {"success": True, "feedback": "结果说明"}
```

```python
{"success": False, "feedback": "具体缺陷与证据", "revision_required": True}
```

Only Verifier feedback triggered revision. A network/format error was not a failed acceptance. Early plans used unique node ID, goal, capability, dependencies and acceptance criteria, at least one Coder and a final Verifier depending on every other node. Negotiation actions: `accept_task`, `reject_task(reason)`, `request_help(recipient,question)` with one reply, `send_message(recipient,content)` without waking the receiver, and `delegate_task(goal,capability,criteria)` creating a child task. Sender identity was runtime-bound; visible inbox/history never meant all private logs were shared.

## Historical limits and recovery

The prototype allowed up to eight planned nodes, four negotiation rounds (1–8 configurable), two delegations per parent, depth two, one revision by default (0–3), 16 Coder tool steps and at most 48 requests in directed integration. It had no unified token/cost cap. Delegation: Coder/Verifier could ask Researcher; Supervisor could use Researcher/Coder/Verifier; Researcher could not delegate. Revision invalidated related Coder and transitive dependents, retaining old results only for audit; old disk files were not automatically erased. Safe boundaries saved the plan, state and router. Interruptions inside handlers/help/nested operations were not blindly replayed. Unpersisted model responses could cost another call on resume. `graph.json` elapsed then described one process, not the later cross-resume metrics.

## Evidence and role handoff

The handoff cited 94 previously passing tests, **not rerun for the handoff**. Two directed HKGAI batches made 37 HTTP requests: `hkgai-validation-3c0ca870f74643b38efbea408b09a75f` passed four of six before exhausting its request budget; `hkgai-validation-4d93c88f65f5486398a82f65e1f101d7` passed the remaining two. Prompts deliberately steered branch choice and failure propagation used fault injection. Only decomposition covered full Docker output acceptance; this was not an open-task score or real interruption/recovery test. Ignored `runs/` data had to be handed off as redacted evidence.

Role 1 owned CLI, scheduler, checkpoint and events; role 2 tools, workspaces and approvals; role 3 memory; role 4 evaluation. Historical checklist: identify commit/owners, verify environment/Docker/tests, run a real graph with local credentials, agree module boundaries, avoid treating defined types as finished features, transfer redacted evidence, and keep protocol/tests/docs synchronized.

[Current checkpoints](../checkpoints.md) · [Current events and metrics](../run-events-metrics.md) · [Historical interface specification](AgentLab_联调接口规范_v1.md).
