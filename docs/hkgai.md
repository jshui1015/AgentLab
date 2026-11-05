# HKGAI 配置与运行

本地 `.env` 支持老师提供的变量：

```dotenv
AGENTLAB_AGENT=mock
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

也支持 LLM_PROVIDER=hkgai 及 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL。
若存在非空 AI_REVIEW_*，该组配置整体优先，不回退使用旧 DeepSeek 密钥。
默认模式仍取决于 AGENTLAB_AGENT；显式运行：

```powershell
python -m src.cli.graph --task tasks/python_heap.json --max-revisions 1
```

客户端使用教师指定网关的 /chat/completions、Bearer 鉴权和非流式响应。
不发送 DeepSeek thinking 或未经确认的 response_format 参数；JSON 动作仍由提示词与后端解析器约束。
官方公开文档支持 Chat Completions 与 Bearer 形式，但公开 Studio 地址不同于教师网关；教师网关与模型需有效密钥实测确认。
参考：https://hkgai-studio.prod.hkchat.app/en/docs/modelhub

HTTP 错误不输出原始响应和密钥。离线测试不会验证账户权限或真实模型可用性。
