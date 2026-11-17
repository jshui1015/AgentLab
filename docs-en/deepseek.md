# DeepSeek model entry point

> English counterpart of [the source document](deepseek.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

DeepSeek is connected to the shared application layer for Gradio, CLI chat and multi-agent Graph, not just the legacy single-agent demo. See [provider switching](llm-providers.md) for configuration precedence.

```dotenv
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=<账户可用模型ID>
LLM_API_KEY=<本地填写>
```

Keep AI_REVIEW_* alongside these settings. Restart the application after switching back to hkgai. Resume must match the checkpoint's provider; legacy checkpoints are interpreted as HKGAI.

```bash
python -m src.cli.app chat
python -m src.cli.app run --task tasks/fibonacci.json
python -m src.ui.gradio_app
```

`DeepSeekClient.complete` does not force JSON. `complete_json` is used for intent, planning, actions, negotiation and verification. Truncation uses shared retry conditions with HKGAI; a complete response must pass backend validation before tools run. Callers enforce retry budgets; network errors are not retried indefinitely.

`python -m src.cli.main --agent deepseek` remains a legacy single-agent demo, not proof of the full Graph safety or verification path. Its fixed-task restrictions are not current system-wide restrictions.

HTTP errors expose only sanitized statuses and explanations. Keys must not enter documentation, checkpoints or logs. Do not paste them into chat, command arguments or evidence.

**Validation boundary:** provider switching has controlled-response regression coverage. Archived real DeepSeek group-task, Docker and independent-verification runs are documented in the [midterm report](archive/midterm-test-results.md); they are not a new complete rerun on this checkout. Use a model ID available to your account; client defaults are not guaranteed for every account.
