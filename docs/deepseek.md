# 历史入口：DeepSeek API

课程运行使用 [HKGAI](hkgai.md)。本文记录旧的单 Agent 接入。

## 配置

Python 代码只使用标准库，通过 HTTPS 调用 DeepSeek，不需要安装 OpenAI SDK。配置读取自项目根目录 .env，环境变量优先。

```dotenv
AGENTLAB_AGENT=mock
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
LLM_API_KEY=在本地填写有效密钥
```

.env 已被 Git 忽略，.env.example 只保存空密钥模板。AGENTLAB_AGENT=mock 可避免不加参数时意外调用 API。不要将真实密钥放入 .env.example。

## 运行

启动 Docker Desktop，然后在项目目录执行：

```powershell
conda activate agentlab
python src/cli/main.py --agent deepseek
```

该命令会向 DeepSeek 发送固定词频任务、动作历史及工具结果，使用账户额度。模型需要生成脚本、请求 Docker 执行，再申请 finish；主程序检查本次执行记录与 result.md 的完整内容。结果和耗时保存在 runs/<任务ID>/run.json。

主循环最多六个动作，每个动作默认允许一次 JSON 格式修正，因此一次运行最多十二次模型请求。HTTP 请求设置 45 秒超时，不自动重试网络或 HTTP 错误。空响应、被截断的响应、无效 JSON 或非法动作不会直接执行工具。HTTP 错误日志只显示状态码和说明，不记录密钥或原始错误响应。

当前仍是单 Agent 固定任务；工具失败会终止任务，尚未实现模型自动修复与重试，也没有多 Agent 协作。

## 验证

```powershell
python -m unittest discover -s tests -v
```

默认测试不读取密钥发起真实请求：HTTP 层使用模拟响应，Docker 仍真实执行。测试通过表示代码路径和故障处理通过检查，不表示个人密钥、账户余额或真实模型任务已验证。真实调用需运行上面的 --agent deepseek 命令。

常见错误：401 表示认证失败；402 表示余额不足；429 表示限流；连接超时请检查网络。若提示模块名不存在，确认导入统一使用 src.orchestration.models。

## 官方接口依据

- https://api-docs.deepseek.com/
- https://api-docs.deepseek.com/api/create-chat-completion/

客户端使用 /chat/completions、JSON 输出、非流式响应和关闭思考模式。模型名由 LLM_MODEL 指定；如果服务更新，以官方文档和教师要求为准。HKGAI 使用独立客户端和配置。
