# Custom group roles and execution

> English counterpart of [the source document](custom-teams.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Implementation: application/scenarios.py, group_tasks.py, runs.py and ui/gradio_app.py. See [architecture](architecture.md).

## Configuration example

The original example is retained verbatim, including its role instructions:

```json
{
  "name": "算法交付团队",
  "agents": [
    {"id":"lead","role":"supervisor","title":"技术负责人","prompt":"规划任务并落实分析到实现的依赖"},
    {"id":"analyst","role":"researcher","title":"算法分析师","prompt":"比较候选算法，明确边界和接口"},
    {"id":"developer","role":"coder","title":"Python开发","prompt":"根据分析实现并运行单测","tools":["read_file","write_file","update_file","run_python","request_clarification"]},
    {"id":"qa","role":"verifier","title":"独立QA","prompt":"核对全部需求并运行独立测试","tools":["run_python"]}
  ]
}
```

Save as a project JSON, e.g. tasks/my-team.json. Top-level fields are exactly name/agents; each member requires id/role/title/prompt and optional tools.

- UTF-8 JSON, at most 64 KiB; duplicate keys and unknown fields rejected.
- 3–9 Agents excluding human:user, exactly one supervisor and verifier, at least one coder.
- Unique safe lowercase-letter-leading ID, max 40 characters; reserved device names rejected. Built-in role-name IDs cannot bind another role.
- Nonempty name ≤80, title ≤100, prompt ≤4000 characters.
- Multiple members may map to coder/researcher. Two Verifiers or no Supervisor are not supported.

## Identity is not the executor

id distinguishes members; title/prompt define jobs; role reuses Supervisor planning, Researcher analysis, Coder tools and Verifier independent review. Registry retains identity and capabilities; coders are not merged into one Agent.

Tools must be within role limits. Omitted JSON coder tools default to basic files/clarification; opt into web/Python/Git explicitly. Coder needs write_file. Verifier defaults to run_python; file reads belong to controlled review. Prompts cannot grant tools or bypass policy. Naming Researcher a web reporter does not add a network loop.

## CLI

```bash
python -m src.cli.app create-scenario --config tasks/my-team.json
python -m src.cli.app conversations --run-id GROUP_ID
python -m src.cli.app send --run-id GROUP_ID --conversation CONVERSATION_ID --start-task --text "先比较算法，再实现负权最短路径并测试"
```

Replace GROUP_ID/CONVERSATION_ID with printed values. Ordinary directed messages use --to MEMBER_ID --text and do not start work. --start-task addresses the group, without --to. Reuse --message-id on launch retries to avoid duplicates. --continue-latest / --continue-from RUN_ID reuse same-group verified output, mutually exclusively.

Course rosters: --roles-file PATH or --archive PATH --scenario software|newsroom|fund. Markdown is limited to 20 KiB and must exactly match a supported course member table with a text prompt block for every member. It does not parse arbitrary Markdown roles; use JSON for custom teams and tool grants.

## Gradio

Choose Custom roles, import JSON or a supported course Markdown, then submit natural-language tasks. Saved settings can create independent new chats; Recent chats reopens the original. Labels may be English; follow the current UI.

## Lifecycle/boundaries

1. Persist team, group and human-to-member direct chats.
2. group_tasks stores message/idempotent launch relation and generates configuration.
3. start_run(..., scenario_roles=roles) creates an independent child run.
4. Graph plans/validates/executes/approves/verifies/reworks and sends receipts back.
5. Use child ID for resume, group ID for messages; execution checkpoints retain the roster.

Member count, node count and worker limit differ. The custom-team plan must assign each non-supervisor member to an initial node: 3–9 members therefore require 2–8 initial nodes. Bounded runtime delegation can add child nodes; only independent, isolated nodes may run concurrently. More than nine members, multiple QA or no lead require changing validation, planning and execution selection, not merely prompts.
