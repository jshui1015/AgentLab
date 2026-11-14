z'z'z'z'z'z'z'z'z'z'z'z'z'z'z'z'z'z'z# 无密钥时实现模型接入接口

## 当前可运行的两个模式

```powershell
conda activate agentlab
python src/cli/main.py --agent mock
python src/cli/main.py --agent json-mock
python src/cli/main.py --agent deepseek
python -m unittest discover -s tests -v
```

mock 直接返回 Action；json-mock 使用固定 JSON 响应，经过与未来真实模型相同的解析入口。两者均不联网、不使用 API Key、没有模型推理，只用于开发测试。当前任务仍是固定词频演示。

deepseek 是已接入的真实模型模式，需要本地有效密钥并消耗 API 额度；配置和验证方法见 [DeepSeek 接入说明](deepseek.md)。

## 调用关系与阅读顺序

1. `src/agents/base.py` 定义 Agent Protocol，约定 `next_action(task, last_result) -> Action`。MockAgent 和 JsonAgent 通过相同方法满足该接口，无需强制继承。数据结构定义在 `src/orchestration/models.py`。
2. `src/llm/client.py` 定义 ModelClient Protocol，约定 `complete(messages) -> str`。DeepSeek 和 HKGAI 客户端均实现该接口。
3. `src/llm/scripted.py` 用预设文本实现这个客户端接口，提供三条词频任务 JSON 响应。
4. `src/agents/json_agent.py` 将任务目标、之前的动作及工具结果放入消息历史，调用客户端，并把响应交给解析器。
5. `src/llm/actions.py` 用 json.loads 解析文本，严格检查动作名称、参数字段和类型，生成 Action。没有使用 eval。
6. `src/cli/main.py` 统一校验并分派动作，执行工具和验收；在 run.json 中记录最终状态、动作结果和 agent_type。

例如 JSON 文本：

```json
{"name": "run_python", "arguments": {"path": "word_count.py"}}
```

会转换为 Action，再执行 DockerRunner.run_python。文件路径是否越界、脚本是否存在，由工具层继续检查。

## 错误处理的边界

JSON 格式错误、未知动作、参数缺失、类型错误或额外字段均被拒绝。JsonAgent 会把校验原因发回客户端，默认最多再请求一次；两次都失败则任务终止，错误进入 run.json。格式修正期间不会执行工具。

工具结果以 ToolResult 回传，JsonAgent 接口可以接收成功或失败结果。目前 run_demo 沿用工具失败立即终止的策略；测试中的失败反馈验证的是接口能力，尚未启用自动修复代码或工具重试。

finish 仍需通过固定词频报告验收。模拟响应无法证明模型任务完成率，不能作为最终课程评测结果。

## 配置

无需配置即可运行，默认 mock。若希望默认使用 JSON 模式，可在项目根目录自行创建 .env：

```dotenv
AGENTLAB_AGENT=json-mock
LLM_PROVIDER=mock
LLM_BASE_URL=
LLM_MODEL=
LLM_API_KEY=
```

模板见 `.env.example`。配置优先级：命令行 --agent 覆盖已验证的默认 agent 配置，环境变量覆盖 .env。配置文件只支持单行 KEY=value、整行注释和可选的成对引号，不支持变量展开、多行或行尾注释。

LLM_PROVIDER 仅允许 mock、deepseek、hkgai。mock/json-mock 模式不会发起 HTTP 请求；deepseek 模式使用这些配置调用官方 API。HKGAI 仍只是预留配置。`.env` 已加入 `.gitignore`，日志不保存 API Key。不要把真实密钥写进源码或提交到仓库。

## 真实模型接入

DeepSeek 已通过 `src/llm/deepseek.py` 实现 ModelClient.complete，并把返回文本交给 JsonAgent；运行模式名称为 deepseek。HKGAI 已通过 src/llm/hkgai.py 接入，课程运行使用 hkgai 模式。配置见 [HKGAI](hkgai.md)。
