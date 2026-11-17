# 岗位 1 交接文档：公共协议、任务调度与 Agent 协作

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

整理日期：2026-11-05。项目周期：2026-11-06 至 2026-11-20。

项目位置：`D:\hkust\NLP\agentlab`。交接人、接手人和交接提交号由团队交接时填写。

本文根据当前代码整理。岗位 1 已交付可运行的协作调度原型，供岗位 2、3、4 接入；不代表课程全部要求已完成。当前真实模型统一使用 HKGAI。

## 1. 已交付内容

| 模块 | 当前能力 | 核心文件 |
| --- | --- | --- |
| 公共数据结构 | Task、SubTask、AgentProfile、Conversation、Message、Artifact、VerificationResult、HumanRequest、RunEvent 与序列化 | `src/orchestration/models.py` |
| 注册表 | 注册 Agent/人类、能力查询、工具权限查询 | `src/orchestration/registry.py` |
| 消息路由 | 私聊/群聊、显式收件人、成员和发送身份校验、消息去重、可见历史 | `src/orchestration/router.py` |
| 动态任务图 | HKGAI 生成计划；检查重复 ID、未知能力、缺失/重复依赖、自依赖和环 | `src/orchestration/scheduler.py`、`src/cli/graph.py` |
| 调度与失败传播 | 按依赖顺序执行；失败下游取消；独立分支继续 | `src/orchestration/scheduler.py` |
| 协商 | 接受、拒绝、求助、发消息、主动委派 | `src/orchestration/negotiation.py` |
| 委派约束 | 权限、总节点数、每父任务委派数和深度检查；子任务结果回传 | `src/orchestration/delegation_policy.py`、`scheduler.py` |
| 有限返工 | 验收失败重跑相关 Coder，使受影响下游和委派结果失效，保留历史 | `src/orchestration/scheduler.py` |
| 持久化 | SQLite 保存任务图、消息、协商轮次/决策、结果及返工历史；安全边界恢复 | `src/orchestration/checkpoints.py`、`src/cli/graph.py` |
| 真实集成验证 | 分解、拒绝、求助、委派、预算耗尽、失败传播六类定向场景 | `src/cli/verify_hkgai.py` |

主链路：用户任务 → Supervisor 规划 → 图校验 → 节点协商 → 执行处理器 → Verifier → 成功或有限返工。调度目前是顺序执行，不是并发调度。

## 2. 接手后如何运行

在项目根目录执行，确保 Anaconda 环境和 Docker Desktop 已就绪。当前实现主要使用 Python 标准库，仓库没有 requirements.txt；不要据此安装不相关依赖。

```powershell
conda activate agentlab
Set-Location D:\hkust\NLP\agentlab
python --version
docker run --rm python:3.13-slim python -c "print('sandbox ok')"
```

在本地 `.env` 配置以下字段，密钥由本人填写，不加入文档、截图或 Git：

```dotenv
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=<本地填写>
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

这组 AI_REVIEW 配置优先于旧 LLM 配置；应整组填写。旧 `.env.example` 仍包含 DeepSeek 示例，不能直接作为当前教师配置。

```powershell
# 离线模型闭环；涉及执行时仍需 Docker
python -m src.cli.main --agent json-mock

# 自动测试，不调用真实模型 API；部分测试需要 Docker
python -m unittest discover -s tests -v

# 正式协作入口：真实 HKGAI，消耗额度并执行 Docker
python -m src.cli.graph --task tasks/word_count.json --max-revisions 1

# 把下面占位符替换成上次打印的 32 位运行 ID
python -m src.cli.graph --resume <运行ID>

# 显式联网集成测试，消耗额度
python -m src.cli.verify_hkgai --max-requests 48
```

`--resume` 不可与 `--task` 或 `--max-revisions` 同用。保留原代码、配置、运行目录和文件。终态失败不会因为恢复而自动重试。日常开发不必重复运行付费测试。

入口区别：`src.cli.main` 是单 Agent 工具闭环；`src.cli.team` 是原固定协作流程；后续协作功能优先接入 `src.cli.graph`。

## 3. 接口约定：队友必须保持兼容的部分

### 3.1 公共对象与执行器

公共类型统一从 `src.orchestration.models` 导入，不另建同名但字段不同的类型。`to_record()` 负责 JSON 序列化，不负责恢复对象或校验外部输入。

注册 Agent 时声明 `id`、`role`、`capabilities`、`allowed_tools`。调度器的 handlers 字典以 **Agent ID** 为键；当前 CLI 恰好令 ID 与角色相同，新增 Agent 时不要混淆。

```python
def handler(node, dependency_results):
    # node 是 SubTask；输入主要为直接依赖结果。
    # 执行成功必须显式返回 bool，不能返回字符串 "true"。
    return {"success": True, "feedback": "结果说明"}
```

结果应可 JSON 序列化，以便保存检查点。不要放客户端实例、异常对象、文件句柄或密钥。运行时还可能传入委派结果和 `__revision__` 返工反馈；不要把所有键都假定为普通依赖 ID。

真正验收失败时，Verifier 处理器返回：

```python
{"success": False, "feedback": "具体缺陷与证据", "revision_required": True}
```

仅注册角色为 verifier 的节点有权触发返工。网络/格式错误不能伪装成验收失败。当前图处理器使用字典返回值；岗位 3 的 VerificationResult 需由适配层转换，定义了数据类并不意味着已全面接入。

### 3.2 计划与协商协议

Supervisor 返回 `{"subtasks": [...]}`，每个节点严格包含：`id`、`goal`、`capability`、`dependencies`、`acceptance_criteria`。当前 CLI 要求至少一个 Coder，且唯一最终 Verifier 汇聚所有其他节点。

协商响应严格为 `{"name": "动作名", "arguments": {...}}`：

| name | arguments | 行为 |
| --- | --- | --- |
| accept_task | `{}` | 接受后才执行处理器 |
| reject_task | `reason` | 本节点失败，下游取消；不自动重新分配 |
| request_help | `recipient_id`、`question` | 调用目标 Agent 一次生成建议，不创建子任务 |
| send_message | `recipient_id`、`content` | 仅投递，不自动唤醒接收者 |
| delegate_task | `goal`、`capability`、`acceptance_criteria` 数组 | 授权后创建并执行子任务，回传父任务 |

协商动作与工具动作是两套协议。现有工具动作是 read_file、write_file、run_python、finish；增加工具需同步解析、分派与执行权限检查。

### 3.3 消息边界

调用 `router.send(actor_id, message)` 时，actor_id 由可信运行时确定，不能采用模型声称的 sender。收件人必须显式列出；群聊成员不等于能看到群里全部定向消息。通过 `history(actor_id, conversation_id)` / `inbox(...)` 获取可见消息。

禁止把 router.snapshot()、整个检查点或全体协商日志直接放进任意 Agent 上下文。它们是运行时审计数据，可能含私聊。当前身份校验仍依赖可信调用方，不是多用户服务端认证。

## 4. 默认预算与返工规则

| 约束 | 当前默认 | 修改位置 |
| --- | --- | --- |
| 总节点数（含动态子任务） | 8 | GraphScheduler.max_tasks |
| 每节点协商轮数 | 4，允许 1～8 | Negotiator.max_rounds |
| 每父任务委派数 | 2 | max_delegations_per_task |
| 委派深度 | 2，初始节点深度为 0 | max_delegation_depth |
| 整张图返工次数 | 1，允许 0～3 | CLI --max-revisions |
| Coder 单次工具循环 | 最多 16 步 | graph 入口 |
| 显式集成测试请求数 | 默认最多 48 | verify_hkgai --max-requests |

这些主要是次数预算，尚非统一 token/费用预算。集成测试的请求上限不等于 graph 正式入口具有同样上限。

默认委派允许 Coder/Verifier → Researcher，Supervisor → Researcher/Coder/Verifier；Researcher 未获委派权限。需同时满足 allowed_tools 和角色/能力授权三元组；模型不可修改规则。委派授权不替代实际工具权限与 HITL。

返工按保守策略重跑失败 Verifier 的所有相关上游 Coder，并使传递下游及相关父子任务结果失效。旧结果进入 invalidated_results，不再作为当前依赖。磁盘旧文件不会被自动删除；新版 Coder 按节点独立执行并通过局部验收，最终验收使用当前有效的产物。

## 5. 检查点与故障排查

每次 graph 运行在 `runs/<运行ID>/` 下保存：

| 文件 | 用途 |
| --- | --- |
| checkpoint.sqlite | 原子保存计划、任务状态、消息、协商进度、执行结果和返工历史 |
| graph.json | 图执行结果、状态事件、协商事件、返工信息及本次进程耗时 |
| Coder 执行记录 | 新版写入 graph.json 的节点结果，临时工作区在执行后清理 |
| 任务产物 | 由任务配置声明的输出文件 |

只有 phase=safe 的检查点支持继续。退出发生在处理器、求助或嵌套委派途中时，恢复会拒绝自动重放，要求核查。当前没有强制恢复参数，不要手改数据库绕过保护；也不支持恢复到某个 Python 工具动作。Windows 文件锁阻止同一任务并发恢复。

若协商请求尚未持久化，恢复可能重复请求模型并增加费用。首次规划保存前退出可能尚无可恢复计划。graph.json 的 elapsed 仅统计本次进程，不是跨恢复累计耗时。

排查顺序：检查 graph.json 的 error/节点状态 → events 与 negotiation_events → 当前 results/invalidated_results → Coder 的 execution。下游 CANCELLED 通常是上游失败的结果；先找最早失败节点。请勿分享原始检查点中的私聊内容。

## 6. 已有验证证据

此前完整 unittest 回归为 **94 项通过**；本次交接整理未重跑，不把历史结果当作新的验证记录。测试入口包括 test_protocol、test_messaging、test_scheduler、test_negotiation、test_delegation、test_delegation_policy、test_graph_revision、test_checkpoints 和 test_hkgai。

真实 HKGAI 六类定向集成验证已覆盖：任务分解、拒绝、求助、主动委派、协商预算耗尽、失败传播。合计 37 次 HTTP 请求，证据来自两批：

- `runs/hkgai-validation-3c0ca870f74643b38efbea408b09a75f/report.json`：32 次请求，前四项通过，最后两项因全局测试请求预算耗尽记为 FAILED。
- `runs/hkgai-validation-4d93c88f65f5486398a82f65e1f101d7/report.json`：5 次请求，补跑预算耗尽和失败传播，两项通过。

这是两批合并覆盖，不是单次六项全通过。协商使用定向提示触发分支，失败传播包含故障注入；不能据此宣称开放任务自主决策质量达标。只有分解场景包含完整真实 Docker 文件产出验收。未完成真实 HKGAI 中断恢复专项验证。

详见 [HKGAI 集成报告](hkgai-integration-report.md)。runs 被 Git 忽略，队友克隆后未必拥有原始报告，应另行移交脱敏证据。

## 7. 各岗位交接

| 岗位 | 接入重点 |
| --- | --- |
| 1 | 调度、用户 CLI、澄清与审批恢复、运行统计 |
| 2 | 私有工作区、成果授权、联网搜索、Git 工具和审批后端 |
| 3 | 按 Agent 隔离的记忆及对照实验 |
| 4 | 正式测试、演示和最终交付 |

当前事件含历史字典结构。统一事件和跨恢复指标按 [联调接口规范](AgentLab_联调接口规范_v1.md) 接入。日期和交付人见 [分工认领书](AgentLab_四人分工认领书.md)。

## 8. 后续联调

子任务粒度已拆分，真实最小堆运行中三个 Coder 节点各自交付不同文件。后续验证新版产物与返工、恢复的组合，并按规范接入人工交互、权限、记忆和统计。正式评测方案在联调试跑后定稿。

## 9. 交接验收清单

- [ ] 记录交接提交号、交接人和各岗位接手人。
- [ ] 队友本地环境、Docker、离线测试可运行。
- [ ] 使用本人本地 HKGAI 配置运行一次 graph，能找到结果与检查点。
- [ ] 阅读消息可见性、委派权限、返工失效和安全恢复限制。
- [ ] 确认各岗位适配入口及待做内容，没有把“类型已定义”误认为“功能已实现”。
- [ ] 移交脱敏真实验证证据，不提交 .env、原始私聊或检查点。
- [ ] 修改公共协议时同步代码、专项文档、兼容性测试，并通知其他岗位。

参考：[公共协议](public-protocol.md)、[消息路由](messaging.md)、[协商](negotiation.md)、[委派](delegation.md)、[委派权限](delegation-permissions.md)、[返工](graph-revision.md)、[检查点](checkpoints.md)。
