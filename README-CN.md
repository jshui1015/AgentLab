# AgentLab 中文说明

AgentLab 是 NLP 课程的多智能体协作系统。HKGAI 负责生成计划和工具动作，Python 运行时负责调度和校验，Docker 隔离执行生成的代码。
可以通过 Gradio 网页或 CLI 使用同一套任务流程。

## 环境与启动

在仓库根目录运行：

```powershell
conda create -n agentlab python=3.13 -y
conda activate agentlab
docker pull python:3.13-slim
python -m pip install -r requirements.txt
```

仅使用 CLI 时，核心功能使用 Python 标准库，可以省略 pip 安装。运行生成的 Python 代码需要 Docker。复制 `.env.example` 为 `.env`，填写课程分配的 `AI_REVIEW_API_KEY`，并核对 `AI_REVIEW_BASE_URL` 和 `AI_REVIEW_MODEL`。密钥保存在本地环境中。

```powershell
python -m src.ui.gradio_app
python -m src.cli.app chat
python -m src.cli.app run --task tasks/fibonacci.json
```

第一条启动网页，浏览器打开终端打印的地址，默认端口为 7860。第二条进入终端聊天，第三条直接运行已有任务配置。真实 HKGAI 调用消耗 API 额度。可用 `python -m src.cli.main --agent json-mock` 进行不调用模型 API 的演示。

## 当前架构

```mermaid
flowchart TD
    UI["Gradio / CLI"] --> APP["共享应用层"]
    APP --> PLAN["任务定义与规划"]
    PLAN --> HKGAI["HKGAI"]
    PLAN --> SCHED["任务图调度器"]
    SCHED --> AGENTS["Researcher / Coder / Verifier"]
    AGENTS --> HKGAI
    AGENTS --> TOOLS["ToolExecutor 与运行时策略"]
    TOOLS --> DOCKER["独立工作区与 Docker"]
    TOOLS --> ADAPTERS["文件、Web 和 Git 工具"]
    TOOLS --> HUMAN["人工澄清与审批"]
    HUMAN --> APP
    SCHED --> STATE["SQLite 检查点、事件与图报告"]
    HUMAN --> STATE
    SCHED --> OUT["已验收产物"]
    OUT --> APP
```

| 模块 | 职责 |
| --- | --- |
| `src/application/` | 聊天、任务生命周期、上传、审批和文件预览，供网页与 CLI 共用 |
| `src/orchestration/` | 计划解析、依赖调度、消息路由、协商委派、检查点和事件 |
| `src/tools/`、`src/sandbox/`、`src/hitl/` | 工具权限、隔离工作区、Docker 执行和人工请求持久化 |
| `src/evaluation/` | 独立验收和产物检查 |
| `src/ui/`、`src/cli/` | 网页与命令行入口 |

Supervisor 负责模型规划。Researcher 按需比较方案或定义接口，Coder 实现并自测，Verifier 独立检查交付物。文件、Web、Git 和 Python 执行由工具层按权限处理。私聊和群聊的消息可见性由会话成员规则控制。

## 任务执行流程

1. **提交需求。** 用户描述目标、交付物和验收条件。聊天解析任务约束，CLI 也可以直接读取任务 JSON。上传或明确授权的文件会保存为任务输入副本。
2. **生成并校验计划。** 符合条件的单模块 Python 任务走短流程，由一个 Coder 实现、一个 Verifier 验收。需要前置分析、独立模块或多阶段交接时，由 HKGAI 生成任务图。调度前校验角色、依赖和产物归属，符合修正条件的无效计划可重试一次。
3. **执行就绪节点。** 依赖成功后启动下游节点。互不依赖的任务可在并行上限内同时运行。下游接收声明的产物和所需的上游分析。
4. **处理人工请求。** 需要澄清或审批时暂停并保存现场。网页可提交决定并继续，CLI 先保存决定，再用 `resume` 恢复。恢复时重新核对执行目标和记录，结果不确定的操作需人工核查。
5. **独立验收和返工。** Verifier 检查交付文件，代码任务实际运行独立测试。验收失败可在预算内触发返工，受影响的结果失效并重新验收。
6. **发布和查看结果。** 成功后发布已验收文件。网页可预览或下载，运行报告可查看节点执行次数、返工次数、总耗时、活跃执行耗时和人工等待耗时。

## 队友可复现的例子

- **短流程**：「实现 Python 快速排序，并编写和运行单元测试。」
- **前置分析**：「先比较 Dijkstra 和 Bellman–Ford，再根据选型实现负权最短路径，并测试可达负环、不可达负环和不可达节点。」
- **上传输入**：上传 UTF-8 的 `sales.txt`，发送「按品类汇总销量，生成 report.md」。每条消息最多 8 个 `.txt` 或 `.md` 文件，单个最多 1 MiB，总计最多 4 MiB。

## 查看状态与恢复

将 `RUN_ID` 和 `REQUEST_ID` 替换为实际值：

```powershell
python -m src.cli.app status --run-id RUN_ID
python -m src.cli.app metrics --run-id RUN_ID
python -m src.cli.app requests --run-id RUN_ID
python -m src.cli.app approve --run-id RUN_ID --request-id REQUEST_ID
python -m src.cli.app resume --run-id RUN_ID
python -m unittest discover -s tests -v
```

本地运行记录和产物保存在 `runs/<run-id>/`。分享评测证据时可以引用运行 ID、任务图、测试结果和指标。

更多说明见 [英文 README](README.md)、[网页使用指南](docs/gradio-ui.md)、[任务图](docs/graph.md)、[审批与恢复](docs/graph-hitl.md) 和 [结构化规划验收记录](docs/evidence/structured-planning-real.json)。
