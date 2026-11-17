# Switching between HKGAI and DeepSeek

> English counterpart of [the source document](llm-providers.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

CLI chat, Gradio and Graph share `LLM_PROVIDER`. Planning, Researcher, Coder and Verifier use the same provider within a task.

Keep local AI_REVIEW_* settings and add:

```dotenv
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=<账户可用的模型 ID>
LLM_API_KEY=<本地填写新密钥>
```

Explicit deepseek reads only LLM_*; explicit hkgai reads AI_REVIEW_*. Without an explicit provider, AI_REVIEW settings retain automatic HKGAI selection. Process environment takes precedence over .env.

Restart Gradio after changes. Ordinary chat is not forced to JSON. Planning, actions, negotiation, Researcher and verification explicitly request JSON and retain controlled truncation retries; incomplete actions are not executed.

New checkpoints record the provider. Resume rejects a mismatch and asks you to switch back. Legacy checkpoints without the field are treated as HKGAI. Keys are not stored in checkpoints.

Validation: `python -m unittest tests.test_provider_switch tests.test_hkgai tests.test_graph_performance tests.test_structured_planning tests.test_negotiation -q`.

The repository contains real DeepSeek group-task and Docker verification records in the [archived midterm report](archive/midterm-test-results.md), including successes and HTTP 402 balance failures. They do not demonstrate a complete rerun on the present checkout. HKGAI has separate historical evidence. Never label scripted-response regressions as real API acceptance.
