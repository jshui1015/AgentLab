# HKGAI 配置与运行

> 文档核对：2026-11-18。当前专题说明；整体入口、动态团队、模型选择与安全边界见架构总览。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

```dotenv
LLM_PROVIDER=hkgai
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=<本地填写>
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

显式选择 hkgai 时读取 AI_REVIEW_*，不回退读取 DeepSeek 的 LLM_*；未指定 provider 且存在 AI_REVIEW 配置时保留自动选择 HKGAI 的兼容逻辑。环境变量优先于 .env。详见 [双提供商配置](llm-providers.md)。

```bash
python -m src.cli.app chat
python -m src.cli.app run --task tasks/python_heap.json --max-revisions 1
python -m src.ui.gradio_app
```

客户端使用课程网关的 Chat Completions、Bearer 鉴权及非流式响应。普通 complete 返回文本，不强制 JSON；结构化调用显式使用 complete_json，包含 response_format=json_object，并由后端继续校验。默认预算 8192 tokens、超时 90 秒；受控截断重试可提高预算，不能执行截断的动作。不会发送 DeepSeek 专属 thinking 字段。

真实调用消耗额度；密钥只保存在忽略的本地 .env 或进程环境。HTTP 错误不输出原始响应和密钥。历史实测见 [CLI 验证](archive/hkgai-cli-validation.md)、[集成报告](archive/hkgai-integration-report.md) 和 evidence/；这些证据不代表 DeepSeek 已通过相同验收。
