# AgentLab documentation (English)

Reviewed 2026-11-18. English counterparts of the current Chinese documentation are in this directory. Historical handoffs and phase reports are under [archive/](archive/README.md); their original dates, examples and results should not be read as the current acceptance status. Runtime code, regression tests, real-model evidence and merges are distinct claims.

[中文文档](../docs/README.md) · [Project README](../README.md) · [Archive](archive/README.md)

## Start here

1. [Architecture and boundaries](architecture.md)
2. [UI and CLI user guide](ui-cli-user-guide.md)
3. [Custom teams and role imports](custom-teams.md)
4. [Model providers](llm-providers.md)
5. [Unified CLI](cli.md)

## Models, chat and input

- [Model interfaces](model-interface.md) · [DeepSeek](deepseek.md) · [HKGAI](hkgai.md)
- [Free-form chat](chat.md) · [Controlled web research](chat-research.md)
- [Natural-language tasks](natural-language-tasks.md) · [Authorized input snapshots](chat-inputs.md)
- [Gradio interface](gradio-ui.md)

## Runs, collaboration and verification

- [Application run APIs](application-runs.md)
- [Dynamic Graph](graph.md) · [Short plans and parallel nodes](graph-performance.md)
- [Negotiation](negotiation.md) · [Delegation](delegation.md) · [Delegation permissions](delegation-permissions.md)
- [Independent Agent verification](agent-verification.md) · [Bounded revision](graph-revision.md)
- [Message routing](messaging.md) · [Run messaging](run-messaging.md)
- [Shared protocol](public-protocol.md)
- [Agent memory](role3-memory.md) · [Memory Lab](gradio-ui.md#memory-lab) · [Development and integration record](../docs/ROLE3_DEVELOPMENT.md)

## Human interaction, safety and recovery

- [Human request CLI](human-requests.md) · [Coder clarification](coder-clarification.md)
- [Graph HITL path](graph-hitl.md)
- [Runtime file and Git approval](runtime-approval-policy.md)
- [Python snapshot approval](python-execution-approval.md)
- [One-action permissions](one-action-permissions.md)
- [SQLite checkpoint recovery](checkpoints.md)
- [Events and cross-resume metrics](run-events-metrics.md)

## Midterm results, historical material and evidence

- [Test results summary](test-results-summary.md): midterm reference runs, the experience loop, timings, browser checks, and hidden defects.
- [Midterm test results](midterm-test-results.md): six real DeepSeek reference runs, [published deliverables](../docs/evidence/midterm-deliverables/README.md), limitations and failures; not a full rerun on the current checkout.


- [Archived handoffs, early implementation notes and midterm report](archive/README.md).
- The original `docs/evidence/` JSON files are shared by both language editions and are not translated or rewritten. See [structured planning](../docs/evidence/structured-planning-real.json) and [short-plan performance](../docs/evidence/real-short-algorithm-performance.json).
- The [sample team JSON](../docs/examples/custom-team.json) is shared. Code examples and role prompts retain their executable original text.

Four runtime roles do not mean four fixed Agents. JSON teams support 3–9 Agents, exactly one supervisor/verifier and at least one coder. The model plan must assign each non-supervisor team member; node count, delegation and parallelism have separate limits.

- [Conversation interaction changes and validation](conversation-interaction.md)
- [Conversation routing fixes and software continuation stability (2026-12-11)](runtime-routing-and-software-stability-20261211.md)
