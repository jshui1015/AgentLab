# Model interfaces and Agent execution entry points

> English counterpart of [the source document](model-interface.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

## Current interfaces

- `src/llm/client.py`: base `ModelClient.complete(messages) -> str` protocol.
- `src/llm/hkgai.py` and `deepseek.py`: HTTP clients also providing `complete_json` and `retry_truncated_json`.
- `src/orchestration/runtime.py:create_agent`: constructs an Agent from validated mode/settings. Shared chat and Graph select settings.provider.
- `src/agents/json_agent.py`: maintains node history, builds observations, requests structured actions and applies budgeted repairs.
- `src/llm/actions.py`: strictly validates actions and arguments without eval; tools then validate actual paths, permissions and targets.

Ordinary chat uses complete; intent routing, planning, actions, negotiation and verification use explicit JSON. Real clients share truncation/empty-response conditions with backward-compatible HKGAI exception names. Scripted clients retain complete compatibility and are not real-model evidence.

## Execution chain

Main entry points: src.cli.app / src.ui.gradio_app → application → Graph → Coder/Verifier → ToolExecutor → safety policies and tools. Legacy run_demo, mock and json-mock under src.cli.main are development/compatibility demonstrations, not the current multi-agent executor.

finish is only a completion declaration. Graph success also requires artifact checks and independent verification. Failed tool results can return to the Agent. Approval and clarification save continuations; safe resume continues the original attempt.

## Configuration and checks

[Provider switching](llm-providers.md) defines LLM_PROVIDER, LLM_* and AI_REVIEW_* precedence. AGENTLAB_AGENT controls the relevant legacy demo, not the unified application's provider.

```bash
python -m src.cli.main --agent mock
python -m src.cli.main --agent json-mock
python -m unittest tests.test_provider_switch tests.test_hkgai tests.test_structured_planning -v
```

mock does no model inference. json-mock parses preset actions; Python actions may still need real Docker. Unit tests do not validate account access, model quality or a complete real DeepSeek workflow.
