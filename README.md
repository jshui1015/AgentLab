# AgentLab

基于 HKGAI、Python CLI、Gradio 和 Docker 的多 Agent 协作原型，用于 NLP 课程项目。

系统由 Supervisor 规划任务，Researcher 分析材料，Coder 编写并执行代码，Verifier 独立验收。模型提出计划和动作，运行时负责身份、权限校验、依赖调度、产物交接和执行记录。

## 当前能力

- **动态任务图**：生成并校验子任务、依赖、输入输出和验收条件，按依赖顺序执行。
- **协商与委派**：支持接受、拒绝、求助、发消息和主动委派，并限制权限、轮次、节点数量和深度。
- **消息隔离**：支持私聊与群聊，校验会话成员和显式接收者，按身份提供可见消息。
- **真实工具执行**：支持受限文件读写，在 Docker 内执行 Python，限制网络、资源和执行时间。
- **子任务产物交接**：Coder 在独立临时目录完成局部任务，下游获取声明输入和有效依赖产物。
- **独立验收与有限返工**：Verifier 审查交付物并生成测试；明确验收失败后，在预算内返工并使受影响结果失效。
- **检查点恢复**：SQLite 保存任务图、消息与执行状态，支持从安全边界恢复。

明确的小型算法采用一个 Coder 与一个独立 Verifier 的短流程；复杂任务支持独立节点有界并行。Graph 已接入持久工作区、联网搜索、Git commit/push、主动澄清、运行时审批和跨恢复累计指标。独立经验记忆仍待岗位 3 后端接入；接口约定见 [联调接口规范 v1](docs/AgentLab_联调接口规范_v1.md)。

## 快速开始

### 1. 准备环境

需要 Git、Python 3.13 和可运行的 Docker。Windows / macOS 可使用 Docker Desktop。

以下以 Conda 为例，在仓库根目录运行后续命令：

```bash
git clone https://github.com/jshui1015/AgentLab.git
cd AgentLab
conda create -n agentlab python=3.13 -y
conda activate agentlab
docker pull python:3.13-slim
```

CLI 核心主要使用 Python 标准库。Gradio UI 是可选依赖，按下面步骤安装 `requirements-ui.txt`。

### 2. 运行离线模型演示与自动测试

```bash
python -m src.cli.main --agent json-mock
python -m unittest discover -s tests -v
```

`json-mock` 使用预设模型响应，不调用模型 API；执行 Python 时仍需要 Docker。自动测试不调用真实模型，部分测试需要 Docker。Mock 结果不作为真实模型性能证据。

### 3. 配置 HKGAI

课程运行统一使用 HKGAI。在仓库根目录创建本地 `.env`：

```dotenv
AGENTLAB_AGENT=mock
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=<填写自己的密钥>
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

也可复制 `.env.example` 到 `.env` 后填写 HKGAI 密钥。环境变量优先于 `.env`；存在非空 `AI_REVIEW_*` 时，该组整体优先于旧 `LLM_*` 配置，应整组填写。真实密钥仅保存在本地，`.env` 已被 Git 忽略。

详细说明见 [HKGAI 配置与运行](docs/hkgai.md)。

### 4. 运行动态多 Agent 任务

```bash
python -m src.cli.app run --task tasks/python_heap.json --max-revisions 1
```

该入口显式使用真实 HKGAI，会消耗 API 额度，并通过 Docker 执行生成的代码。`--max-revisions` 可设为 0–3，默认 1，是整张图共享的返工预算。

最小堆示例要求交付 `heap.py`、`test_heap.py` 和 `README.md`。更多机制见 [动态任务图](docs/graph.md) 和 [独立 Agent 验收](docs/agent-verification.md)。

### 5. 启动 Gradio UI

```bash
python -m pip install -r requirements-ui.txt
python -m src.ui.gradio_app
```

浏览器打开 `http://127.0.0.1:7860`。UI 支持自然语言对话与任务、实时活动、澄清/审批、恢复及文件预览，直接调用公共应用层。默认仅本机访问、不创建公开分享链接。说明见 [Gradio UI](docs/gradio-ui.md)。

## 运行入口与示例任务

| 入口 | 用途 |
| --- | --- |
| `python -m src.ui.gradio_app` | Gradio 对话、运行状态、审批恢复与工作区预览 |
| `python -m src.cli.app chat` | 自由对话、实时信息自动搜索、自然语言任务，支持会话恢复 |
| `python -m src.cli.app run --task tasks/python_heap.json` | 统一运行入口，使用 HKGAI |
| `python -m src.cli.app status --run-id <运行ID>` | 查询检查点和节点状态 |
| `python -m src.cli.app metrics --run-id <运行ID>` | 查询节点、执行和返工指标 |
| `python -m src.cli.app resume --run-id <运行ID>` | 从安全检查点恢复 |
| `python -m src.cli.main --agent json-mock` | 单 Agent 离线模型闭环 |
| `python -m src.cli.team --agent json-mock --task tasks/beijing_time.json` | 固定 Supervisor / Coder / Verifier 协作 |
| `python -m src.cli.graph --task tasks/python_heap.json` | 当前动态任务图入口，使用 HKGAI |
| `python -m src.cli.verify_hkgai --max-requests 48` | 显式联网定向集成验证，消耗 API 额度 |

`main` 支持 `mock`、`json-mock`、`deepseek`、`hkgai`；`team` 支持 `json-mock`、`hkgai`。DeepSeek 作为历史适配保留，课程运行使用 HKGAI。

| 任务配置 | 内容 |
| --- | --- |
| `tasks/word_count.json` | 词频统计 |
| `tasks/line_count.json` | 行数统计 |
| `tasks/normalize_spaces.json` | 空格规范化 |
| `tasks/beijing_time.json` | 北京时间输出 |
| `tasks/python_heap.json` | 最小堆实现、测试与说明 |

任务 JSON 定义 `name`、`goal`、`inputs`、`outputs`、`validator`。新版动态任务可使用 `"validator": "agent"`，声明 `.py`、`.md`、`.txt` 产物；原有固定验证器继续供旧入口和回归测试使用。参见 [任务配置说明](docs/generic-tasks.md)。

## 运行结果与恢复

每次运行在 `runs/<运行ID>/` 下保存记录。不同入口生成的文件不同：

| 文件 | 内容 |
| --- | --- |
| `run.json` | 单 Agent 的动作、工具结果和最终状态 |
| `collaboration.json` | 固定协作链路的整体状态和尝试记录 |
| `graph.json` | 动态任务图、节点结果、协商、返工和耗时记录 |
| `checkpoint.sqlite` | 动态任务图的持久化检查点 |
| 声明的输出文件 | 动态图最终验收通过后发布的交付物 |

恢复命令，将占位符替换成入口打印的 32 位运行 ID：

```bash
python -m src.cli.graph --resume <运行ID>
```

恢复需保持同一代码版本、工作目录与配置。已完成节点会跳过；若中断发生在工具循环或其他不安全边界，程序要求核查，不自动重放。恢复复用已持久化的动作和执行记录；外部结果不确定时进入 UNKNOWN，禁止自动重复执行。`graph.json` 的 `elapsed` 为单次进程耗时；`metrics` 另显示跨恢复总耗时、累计活跃耗时与人工等待耗时。

`runs/` 已被 Git 忽略。运行记录可能包含任务和私聊内容，分享证据时应选择性整理。详细限制见 [检查点与恢复](docs/checkpoints.md)。

## 项目结构

```text
AgentLab/
├── src/
│   ├── application/      # CLI 与 Gradio 共用的运行应用接口
│   ├── config.py         # 环境变量与 .env 配置
│   ├── agents/           # Agent 接口、Mock 与 JSON 决策循环
│   ├── llm/              # 模型客户端、预设响应与动作解析
│   ├── orchestration/    # 协议、调度、消息、委派、产物与检查点
│   ├── tools/            # 文件、搜索、Git 与审批工具网关
│   ├── sandbox/          # Docker 执行与持久工作区
│   ├── evaluation/       # 固定验证器与独立 Agent 验收
│   ├── cli/              # 统一子命令、终端展示与兼容入口
│   ├── ui/               # Gradio 对话、任务和工作区界面
│   ├── memory/           # 岗位3后端预留，尚未接入
│   └── hitl/             # 澄清、审批与执行记录持久化
├── tasks/                # JSON 任务配置与 fixtures 文本输入
├── tests/                # unittest 自动测试
├── docs/                 # 机制、接口、交接与验证文档
├── runs/                 # 本地运行记录和产物，不纳入 Git
├── .env.example          # HKGAI 配置模板
└── README.md
```

## 文档导航

| 主题 | 文档 |
| --- | --- |
| 配置与主流程 | [HKGAI](docs/hkgai.md) · [动态任务图](docs/graph.md) · [任务配置](docs/generic-tasks.md) |
| 运行消息 | [conversations / messages / send](docs/run-messaging.md) |
| Graph 审批主链路 | [ToolExecutor、等待与恢复](docs/graph-hitl.md) |
| 人工请求与审批 CLI | [requests / answer / approve / reject](docs/human-requests.md) |
| 自然语言任务 | [自动规划、执行与结果反馈](docs/natural-language-tasks.md) |
| 运行时审批策略 | [已有文件变更和Git提交](docs/runtime-approval-policy.md) |
| 运行事件与计时 | [原子检查点、跨恢复指标口径](docs/run-events-metrics.md) |
| 聊天文件输入 | [文件授权、快照与节点交接](docs/chat-inputs.md) |
| 聊天联网 | [受控搜索循环与来源审计](docs/chat-research.md) |
| 自由对话 | [聊天命令、会话与执行边界](docs/chat.md) |
| 统一 CLI | [命令、状态展示与退出码](docs/cli.md) |
| 公共应用接口 | [启动、状态、恢复与指标](docs/application-runs.md) |
| 数据与联调接口 | [公共数据协议](docs/public-protocol.md) · [联调接口规范 v1](docs/AgentLab_联调接口规范_v1.md) |
| Agent 协作 | [消息路由](docs/messaging.md) · [协商](docs/negotiation.md) · [主动委派](docs/delegation.md) · [委派权限](docs/delegation-permissions.md) |
| 验收与恢复 | [独立 Agent 验收](docs/agent-verification.md) · [有限返工](docs/graph-revision.md) · [检查点](docs/checkpoints.md) |
| 团队交接 | [岗位 1 交接](docs/role1-handoff.md) · [四人分工认领书](docs/AgentLab_四人分工认领书.md) |
| 历史验证证据 | [HKGAI 集成验证报告](docs/hkgai-integration-report.md) |
| 早期实现参考 | [Mock Agent](docs/mock-agent.md) · [模型接口](docs/model-interface.md) · [固定协作](docs/collaboration.md) · [DeepSeek](docs/deepseek.md) |

部分早期文档保留当时的实现状态；当前动态图行为优先参考 `graph.md`、`agent-verification.md` 和代码。联调规范包含后续接口约定，不代表所有功能已实现。

## 协作与评测约定

项目组内周期与岗位交付节点见 [四人分工认领书](docs/AgentLab_四人分工认领书.md)，课程截止时间与正式测试规则以教师通知为准。

- 课程模型统一使用 HKGAI；文档任务产物使用 Markdown / TXT，代码和配置使用各自所需格式。
- 修改需附运行方法、对应测试或可复现证据；历史验证结果不替代当前版本复测。
- 整体完成率和子任务完成率分别统计，失败、崩溃与超时计入分母。
- 人工等待单独记录；是否从官方耗时扣除、是否允许跨任务保留记忆，以正式评测协议为准。
- 定向集成验证用于检查接口和运行时分支，不等同于未知任务上的自主表现或正式测试成绩。

后续主要工作包括接入人工审批、持久私有工作区与隔离记忆，完善工具和累计统计，开展记忆对照实验，并整理正式架构、评测与演示材料。

Python 执行审批与跨进程 Verifier 恢复说明：[执行快照审批](docs/python-execution-approval.md)。

按任务申请单次网页抓取权限：[一次性权限](docs/one-action-permissions.md)，示例任务 `tasks/restricted_fetch.json`。

Graph 性能优化与并行控制：[短流程、合并测试和独立节点并行](docs/graph-performance.md)。
