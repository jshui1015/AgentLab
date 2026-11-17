# AgentLab 中文说明

AgentLab 是 NLP 课程的多智能体协作系统，**当前模型提供商为 DeepSeek**。Python 运行时负责调度和校验，Docker 隔离执行生成的代码；Gradio 网页和 CLI 共用同一套应用接口。

**群聊角色由用户自定义，不固定为四个 Agent。** 用户可配置成员身份、岗位名称、职责提示词和允许的工具，再复用现有 Graph 完成规划、执行与独立验收。HKGAI 仍作为可切换提供商保留。

## 环境与启动

在仓库根目录运行：

```powershell
conda create -n agentlab python=3.13 -y
conda activate agentlab
docker pull python:3.13-slim
python -m pip install -r requirements.txt
```

仅使用 CLI 时，核心功能使用 Python 标准库，可以省略 pip 安装。运行生成的 Python 代码需要 Docker。复制 `.env.example` 为 `.env`，按当前 DeepSeek 配置填写：

```dotenv
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=<账户可用的模型ID>
LLM_API_KEY=<本地填写DeepSeek密钥>
```

原有 `AI_REVIEW_*` 可以同时保留。切回 HKGAI 时，将 `LLM_PROVIDER` 改为 `hkgai` 并重启 Gradio；聊天、规划、开发和独立 QA 统一使用选中的提供商。尚未完成的任务应使用原提供商恢复。密钥仅保存在本地，禁止提交到仓库。详见 [模型切换](docs/llm-providers.md)。

```powershell
python -m src.ui.gradio_app
python -m src.cli.app chat
python -m src.cli.app run --task tasks/fibonacci.json
```

第一条启动网页，浏览器打开终端打印的地址，默认端口为 7860。第二条进入终端聊天，第三条直接运行已有任务配置。真实模型调用消耗 API 额度。可用 `python -m src.cli.main --agent json-mock` 进行不调用模型 API 的演示。

## 文档与版本边界

[文档索引](docs/README.md) · [English docs](docs-en/README.md) · [完整架构](docs/architecture.md) · [自定义群聊角色](docs/custom-teams.md) · [模型切换](docs/llm-providers.md)。文档反映当前工作区的实现。

- [UI 与 CLI 使用指南](docs/ui-cli-user-guide.md)介绍环境启动、导入角色、群聊任务、审批和查看交付物。
- [归档的中期测试结果](docs/archive/midterm-test-results.md)记录该轮评测的运行 ID、耗时、已验收交付物及后续复测失败。

### 中期测试成果

**三个课程场景的 6 项任务、22 个子任务均通过**，依据为六条真实 DeepSeek 运行记录。每个团队的两项任务都在同一群聊完成。软件组在已验收的会议室预约系统上续作了仪表盘，新闻组交付了校园 AI 报道和事实核查文章，基金组交付了模拟投资方案和离线 HTML 幻灯片。

以上数字对应报告中的六条参考运行。当前版本仍待完整重跑六项任务。

## 当前架构

以下是 [完整架构说明](docs/architecture.md) 的简图；[英文版](docs-en/architecture.md) 说明相同的分层和边界。

```mermaid
flowchart TD
    CLI[统一 CLI] --> APP[application 公共业务接口]
    UI[Gradio] --> APP
    APP --> INTENT[意图解析与输入授权]
    APP --> GROUP[团队配置与群聊任务桥接]
    INTENT --> GRAPH[任务定义 / 规划校验 / Graph 调度]
    GROUP --> GRAPH
    GRAPH --> AGENT[按成员身份执行 Supervisor / Researcher / Coder / Verifier]
    AGENT --> MODEL[LLM_PROVIDER: DeepSeek 或 HKGAI]
    AGENT --> EXEC[ToolExecutor / 权限 / 审批策略]
    EXEC --> FILES[文件 / Web / Git]
    EXEC --> DOCKER[隔离工作区 / 执行快照 / Docker]
    EXEC --> HITL[HumanApprovalService / approval.sqlite]
    GRAPH --> CHECKPOINT[checkpoint.sqlite: 状态 / continuations / 事件 / 计时]
    GRAPH --> DELIVERY[独立验收 / 返工 / 发布 / graph.json]
    DELIVERY --> APP
    GRAPH -. 执行前检索与验收后记录 .-> MEMORY[可配置的记忆后端]
```

普通聊天、已有 JSON 任务、自定义团队群聊共用应用层；群聊消息可启动多个关联的 Graph 子运行，普通问答或受控查证不必启动 Graph。成员身份与执行角色分离；仅互不依赖且工作区隔离的节点能并行。记忆适配层存在，不代表记忆后端或对照实验已完成。

## 任务执行流程

1. **从聊天或任务配置开始。** 在 Gradio 使用默认团队或导入角色，再用自然语言描述目标和交付物。CLI 也可直接运行任务 JSON。系统按需澄清缺失的信息，并为执行保存已授权的输入副本。
2. **承接同一群聊的交付物。** 在 Gradio 发起续作时，系统可把同一群聊中已验收的交付物作为只读输入。有多个可能匹配的交付时，可以指定项目或文件名。CLI 可用 `--continue-from` 显式指定上一次运行。
3. **生成并校验任务图。** 默认团队中符合条件的独立 Python 任务由一个 Coder 实现、一个 Verifier 独立验收。其他任务由配置的模型规划。运行前校验角色、依赖和产物归属。需要联网取证时，来源清单必须由有联网权限的角色负责。如果用户要求先确认选题，首轮只交付有来源支撑的候选提案。
4. **执行就绪节点。** 独立节点可在并行上限内同时执行，下游接收声明的输入和相关分析。文件、联网、Git 和 Docker 操作受工具权限控制。模型规划的任务可在运行时限制内协商和委派。
5. **处理人工请求并恢复。** 执行中需要澄清或审批时保存检查点。Gradio 提交决定后尝试自动恢复。CLI 先保存决定，再执行 `resume`。恢复前核对已保存的动作与执行记录。
6. **独立验收并交付。** Verifier 检查产物，代码任务会运行独立测试。验收失败可在预算内返工并重新验收受影响的结果。成功后发布已验证文件，可在运行报告和指标中查看节点状态、执行次数、返工次数、总耗时、活跃执行耗时和人工等待耗时。

操作步骤和命令见 [UI 与 CLI 使用指南](docs/ui-cli-user-guide.md)。

## 用户自定义群聊角色

用户可自行组合团队，指定每名成员的 ID、岗位名称、职责提示词及工具范围。例如技术负责人、算法分析师、开发工程师、记者或编辑等岗位，会映射到已有执行角色，不需要另建一套执行系统；多个不同成员可以使用相同执行角色，仍保留独立身份。

Gradio 角色初始化入口支持上传 **Markdown（`.md`）角色设定文件和 JSON（`.json`）团队配置**。自定义 JSON 团队也可用 `python -m src.cli.app create-scenario --config tasks/my-team.json` 创建团队。成员身份和岗位提示词映射到既有执行角色，共用 Graph、工具安全与恢复机制。支持 3–9 名 Agent（不含用户），恰好一个 supervisor、一个 verifier，至少一个 coder；多个成员可映射为 coder。课程 Markdown 导入保留既有名单映射。

团队人数、任务节点数和并行度并不相同。自定义团队计划必须给每个非 supervisor 成员分配一个初始执行节点，因此 3–9 名成员对应 2–8 个初始节点；运行中还可受限委派子节点，只有依赖和工作区互不冲突的节点才并行。详见 [配置格式与限制](docs/custom-teams.md)。

### 创建并使用自定义团队

1. 在 Gradio 选择 **Custom roles**，上传角色 `.md` 或团队 `.json` 文件，再选择 **Import roles and start chat**。
2. 在群聊中直接提交自然语言任务，系统按配置成员进行规划和执行。
3. 在任务面板处理澄清和审批，在工作区查看已验收产物。

也可以通过 CLI：

```bash
python -m src.cli.app create-scenario --config docs/examples/custom-team.json
python -m src.cli.app send --run-id GROUP_ID --conversation CONVERSATION_ID --start-task --text "先分析需求，再完成实现并独立测试"
```

支持的课程 Markdown 角色文件也可通过 CLI 导入：

```bash
python -m src.cli.app create-scenario --roles-file "path/to/01_role_initialization.md"
```

请替换为实际角色文件路径。**当前 Markdown 需符合已支持的课程名单与岗位提示词格式，不会自动解析任意 Markdown 散文或任意自定义名单。** 自由配置成员 ID、执行角色和工具权限时使用 JSON。角色设定文件应上传到 **Role Initialization**，而非普通消息的附件区域。

将 `GROUP_ID` 和 `CONVERSATION_ID` 替换为创建命令返回值。岗位配置不会绕过工具权限、人工审批、Docker 隔离或独立验收。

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
