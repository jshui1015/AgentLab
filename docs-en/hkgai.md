# HKGAI configuration and execution

> English counterpart of [the source document](hkgai.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

```dotenv
LLM_PROVIDER=hkgai
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=<本地填写>
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

Explicit hkgai reads AI_REVIEW_* and does not fall back to DeepSeek LLM_* values. If no provider is specified but AI_REVIEW settings exist, legacy automatic HKGAI selection remains. Process environment overrides .env. See [dual-provider settings](llm-providers.md).

```bash
python -m src.cli.app chat
python -m src.cli.app run --task tasks/python_heap.json --max-revisions 1
python -m src.ui.gradio_app
```

The client uses the course gateway's Chat Completions, Bearer authentication and non-streaming responses. Ordinary complete returns text without forced JSON. Structured calls explicitly use complete_json with response_format=json_object and backend validation. Defaults are 8192 output tokens and a 90-second timeout. Controlled truncation retries may increase the budget; truncated actions never execute. DeepSeek's thinking field is not sent.

Real requests consume quota. Keys stay in ignored local .env files or process environment. HTTP errors do not expose raw responses or keys. Historical evidence: [CLI validation](archive/hkgai-cli-validation.md), [integration report](archive/hkgai-integration-report.md) and evidence/. These records do not establish equivalent DeepSeek acceptance.
