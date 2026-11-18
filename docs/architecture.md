# 当前架构与实现边界

核对日期：2026-11-18。本文描述当前工作区代码，不代表所有改动已提交、合入 main 或通过真实模型验收。文档入口见 [文档索引](README.md)。

## 分层与调用链

```mermaid
flowchart TD
    UI["Gradio / CLI"] --> APP["应用服务"]
    APP --> PERSONAL["普通聊天"]
    APP --> GROUP["群聊：团队配置、消息与子运行"]
    APP --> JSON["已有任务 JSON"]
    PERSONAL --> DIRECT["直接回答、澄清或受控联网查证"]
    PERSONAL --> START["start_run：任务配置和冻结输入"]
    GROUP --> START
    GROUP <-->|"续作匹配已有交付"| DELIVERY["已验收交付物"]
    JSON --> START
    START --> PLAN["确定性短计划或模型计划，执行前校验"]
    PLAN --> SCHED["依赖调度器与消息路由"]
    SCHED --> AGENT["Agent 处理器：执行角色、成员身份与授权工具"]
    AGENT --> MODEL["DeepSeek 或 HKGAI"]
    AGENT --> EXEC["ToolExecutor 与权限检查"]
    EXEC --> ADAPTERS["按权限访问文件、联网与 Git"]
    EXEC --> DOCKER["独立工作区与 Docker 执行快照"]
    AGENT -->|"主动澄清"| HITL["人工请求与执行记录：approval.sqlite"]
    EXEC -->|"需审批"| HITL
    HITL -->|"由网页或 CLI 保存决定"| APP
    SCHED <-->|"保存与恢复"| CP["checkpoint.sqlite：状态、续作现场、事件、计时"]
    SCHED --> QA["独立验收"]
    QA -->|"预算内返工"| SCHED
    QA -->|"通过"| DELIVERY
    SCHED --> REPORT["运行报告和指标"]
    SCHED <-->|"执行前检索，终态写回"| MEM["GraphMemory 与按 Agent 隔离的 SQLite 存储"]
```

| 目录 | 职责与主要入口 |
| --- | --- |
| `src/application/` | `assistant/chat/research` 处理对话和查证；`inputs/uploads` 授权与快照；`runs` 管理运行；`scenarios/group_tasks` 管理团队与群聊任务；`human_requests/messaging/workspace` 提供人工交互和只读展示 |
| `src/cli/` | `app.py` 注册命令，处理参数和展示；直接调用应用层，不通过另一个 Python 进程复用 Graph |
| `src/ui/` | Gradio 会话、团队设置、上传、实时进度、审批和产物预览 |
| `src/orchestration/` | 任务定义、结构化规划、成员注册、消息可见性、协商委派、DAG 调度、工具循环、检查点、事件及记忆适配 |
| `src/agents/`、`src/llm/` | Agent 协议、JSON 动作解析、HKGAI/DeepSeek 客户端和脚本化测试模型 |
| `src/tools/` | 统一工具分派、工作区和网络硬限制、敏感动作审批、一次性权限 |
| `src/sandbox/` | 独立工作区、依赖环境、代码审查、只读执行快照、Docker 与声明输出回收 |
| `src/hitl/` | 人工澄清、审批决定和动作执行记录 |
| `src/evaluation/` | 独立 Verifier、任务验证器及报告质量检查 |
| `src/memory/` | SQLite 按 Agent 隔离的经验存储与检索；兼容 `retrieve_memory` / `record_experience`，已接入 Graph 的规划、执行、验收与恢复；见[记忆后端](role3-memory.md) |

## 三条入口，共用一条执行主链路

1. 普通聊天：自然语言解析为 `answer / research / task / clarify`。稳定问答直接回复；实时信息进入受控联网循环；交付或执行要求进入任务。
2. JSON 任务：`start_run()` 加载已有配置，进入同一 Graph。
3. 自定义群聊：持久化团队与会话；`group_tasks` 将用户消息转为关联子运行，再调用 `start_run(..., scenario_roles=...)`。群聊可以关联多次运行，不等同于一个永久执行的 Graph。

## 团队身份与执行角色

成员 `id` 用于任务分配、消息和执行身份；`title/prompt` 表达岗位职责；`role` 选择既有执行处理器。多个成员可映射为 `coder`，仍保留各自上下文、工具范围和工作区。详见 [自定义团队](custom-teams.md)。

JSON 团队支持 **3–9 名 Agent（不含用户）**，恰好一个 supervisor、一个 verifier，至少一个 coder；researcher 可选。课程 Markdown 使用已有名单映射，不是任意角色 Markdown 解析器。自定义团队会要求除 supervisor 外的所有成员都出现在初始计划中，因此 3–9 人对应 2–8 个初始执行节点；运行时委派可再创建受预算约束的节点。节点数仍不等于并行度，模型规划上限也不是任意规模团队保证。

### 底层执行角色

| 角色 | 职责与输出 |
|---|---|
| `supervisor` | 负责规划、任务分配与协商委派。任务图由调度器校验，委派受运行时的权限与预算限制。 |
| `researcher` | 分析需求、比较方案、提出接口或验收建议。结论写入 `feedback` 供下游使用，内置角色没有联网或文件工具权限。 |
| `coder` | 调用授权工具并生成声明的文件，例如代码、报告或来源清单。记者可以映射到此角色，再单独配置联网权限。 |
| `verifier` | 对照验收条件独立核查交付物，按需运行测试，并返回验收结论或可触发返工的反馈。 |

自定义团队成员保留自己的身份、职责提示词与工具权限。底层执行角色决定系统使用哪条执行流程。

## 规划与执行

- 新聊天任务只有结构化 `planning.scope=single_coder`，且无额外角色、阶段依赖、分开交付或外部查证要求，并通过现有 Python/产物/权限限制时，才能走 Coder → 独立 Verifier 短流程。
- 显式协作要求优先；`uncertain` 和自定义团队走模型规划。旧 JSON 无 planning 时保留兼容判断。
- 调度前校验任务图、角色要求、直接依赖和产物归属；不合法计划反馈具体错误，在本次规划预算内修正，仍不合格则不启动节点。
- 只并行无依赖且工作区隔离的节点；并行上限不等于团队成员数量。
- Coder 工具循环与 Verifier 都通过受控执行入口；完成声明不等于最终验收成功。下游只能读取授权输入和声明交接产物。

## 交付与需求追踪

当前产物数量上限为 `MAX_ARTIFACT_FILES=64`，不等于上传文件数量上限 8。支持声明 `.py/.md/.txt/.html` 和受控静态 Web 资源，目录不是文件产物；具体扩展名与路径以 artifact_paths 和文件策略校验为准。运行时生成的数据库、JSON、CSV 等作为运行行为描述，不能随意当作声明产物。

任务还可保留原始请求、人工澄清与结构化需求账本，规划和验收需追踪关键要求；上下文压缩不能删掉影响交付的约束。相关检查位于 requirements、delivery_language 和 evaluation；实现存在不代表其所有场景已通过最新全量回归。

## 人工等待与恢复

`WAITING_HUMAN` 用于主动澄清；`WAITING_APPROVAL` 用于敏感动作、Python 风险审批及可申请的一次性 fetch_url 权限。CLI `answer/approve/reject` 只保存决定，之后 `resume`；页面可串联保存与恢复。

批准绑定实际目标、参数、身份、轮次和阶段；Python 还绑定挂载文件清单及沙箱配置。目标变化时旧批准失效。工作区越界、禁止网络目标等硬限制不能通过审批绕过。执行记录防止重复动作；不确定执行状态进入 UNKNOWN，不能自动重放。

Python 默认 `AGENTLAB_PYTHON_APPROVAL=risk`，代码审查发现风险才申请；非 risk 配置（建议显式 all）要求每次执行审批。两种模式都使用受控执行快照，批准不是对任意代码安全的保证。

恢复沿用原计划、模式、预算和 continuation，澄清/审批恢复不增加 attempt。新检查点记录提供商；不同 provider 不得静默恢复，历史未记录者按 HKGAI 处理。

## 工作上下文与跨任务记忆

- **工作记忆**：任务目标、计划、输入、上游产物和待处理请求留在本次运行。检查点保存暂停前的图状态、事件和续作现场。
- **情节记忆**：长期 SQLite 记录来源运行、子任务、轮次、执行结果和验收范围。
- **经验记忆**：根据工具动作和验收反馈生成摘要。返工导致结果失效时，保存触发修订的具体反馈。
- **可检索记忆**：按 Agent ID 和执行角色限制范围，以目标和验收条件匹配经验。动态规划、执行及验收阶段各自按需读取。等待人工时不写终态经验，恢复保留原记忆模式、数据库以及去重状态。

聊天生成的任务默认开启记忆。直接运行已有 JSON 按文件设置，省略时关闭。评测可显式指定记忆模式。见[记忆实现](role3-memory.md)及[测试总报告](test-results-summary.md)。

## 文件、状态和指标

上传输入只支持 UTF-8 `.txt/.md`，最多 8 个，单文件 1 MiB，总计 4 MiB；显式路径授权与上传授权都由程序决定，不由模型扩权。启动前保存快照，后续运行和恢复不依赖原文件。工作区区分输入、草稿、待审批和已验收文件。

`checkpoint.sqlite` 原子保存节点状态、continuations、run_events、timing；`approval.sqlite` 保存人工请求和执行记录；`graph.json` 是报告而非唯一恢复依据。群聊也有自己的检查点，不应把群组 ID 与执行子运行 ID 混用。

完成率 = 成功 /（成功 + 失败 + 取消），等待节点不入分母，零分母为 None。执行次数来自 attempt_count，返工次数来自 revisions。总耗时含等待和停机；活跃耗时累计进程实际处理时间；人工等待截止到决定的 resolved_at。旧运行缺少跨恢复计时字段时显示 N/A。

## 实现、验证和发布状态

- HKGAI 协作、短流程、审批与恢复已有真实证据，见 `docs/evidence/`；证据只覆盖所记录的任务、配置和提交状态。
- DeepSeek 是当前推荐的新任务提供商；共享入口、文本/JSON 分离及真实群聊任务记录已存在。历史报告不等于当前提交已重跑全部场景。HKGAI 保持兼容并有独立历史证据。
- 普通聊天触发的 Graph 默认开启记忆。工作上下文保存在检查点，长期记录按 Agent ID 和执行角色隔离，保存历史结果与可复用经验，并在后续任务中检索。真实闭环已验证，开关对照尚未显示稳定提速。见[测试总报告](test-results-summary.md)。
- 当前文档更新不宣称浏览器交互、全量回归或所有人数团队均已真实验收。测试集、依赖、模型和运行环境需随验收记录注明。
