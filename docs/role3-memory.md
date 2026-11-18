# 岗位 3 记忆后端与主流程

基于上游 `ad83761` 开发，交付持久化 provider、Graph 生命周期接入和原 Gradio 的记忆实验面板。仓库边界见 [独立开发说明](ROLE3_DEVELOPMENT.md)。

合并前 21 项后端、12 项运行时／网页业务、3 项测试配置与预算、12 项量化数据专项，以及 497 项全量回归全部通过，见[验证报告](role3-validation.md)。网页使用见 [Memory Lab](role3-memory-lab.md)，量化数据与批跑见 [memory-ab-v1](../benchmarks/memory_ab/v1/README.md)。

## 配置与接口

后端只使用 Python 标准库，无需新增依赖或模型 API。

```bash
export AGENTLAB_MEMORY_PROVIDER=src.memory
# 可选：每次对照实验使用自己的绝对数据库路径。
export AGENTLAB_MEMORY_DB=/absolute/path/to/experiment/experiences.sqlite
```

默认数据库为仓库内 `runs/memory/experiences.sqlite`；相对路径也以仓库根目录为准。模块导入、构造 MemoryStore 和读取不存在的记忆均不创建数据库，第一次合法写入时创建目录及表。默认路径已被 Git 忽略。

```python
from src.memory import retrieve_memory, record_experience

memory_id = record_experience("dev-a", {
    "task_id": "task-a",
    "subtask_id": "statistics",
    "attempt": 1,
    "role": "coder",
    "outcome": "FAILED",
    "validation_scope": "final",
    "topics": ["text", "testing"],
    "summary": "计算均值前处理空输入，并增加边界测试。",
    "feedback_summary": "独立空输入测试出现除零。",
    "applicability": "统计计算任务，按当前验收条件确定空输入输出。",
})
items = retrieve_memory("dev-a", "coder", "text 空输入", limit=3)
```

`record_experience` 返回稳定的字符串记忆 ID。必填字段为 `task_id`、`subtask_id`、`attempt`、`role`、`outcome` 和 `summary`。任务级规划经验可以使用 `subtask_id="__planning__"`。

`validation_scope` 允许 `final/local/local_or_failed/unverified`，默认 `unverified`，避免将未经说明的成功直接当成最终验收。`outcome` 只允许 `SUCCEEDED/FAILED/CANCELLED/INVALIDATED`；等待、运行中和 UNKNOWN 不作为终态经验写入。

可选 `topics` 最多 16 个标签；`summary/feedback_summary/applicability` 分别最多 1200/400/200 字符。可接受旧适配器的 `idempotency_key` 字段，但它不参与身份授权或覆盖操作。

检索返回列表，每项包含兼容适配器的 `id/actor_id/summary/source_task_id`，以及 `role/subtask_id/attempt/outcome/validation_scope/score/created_at`。摘要包含结果、验收范围、反馈和适用条件，避免适配器裁掉其他字段后丢失失败信息。

## 隔离、去重与检索

- 所有检索同时按 `actor_id` 和 `role` 筛选。同一个 role 不意味着同一个 Agent。
- 调用身份由可信运行时传入，不能使用模型自行声明的 actor_id。该接口的范围筛选不替代服务端用户认证。
- SQLite 唯一约束为 `(actor_id, task_id, subtask_id, attempt)`。相同内容重放返回相同 ID；相同身份键但内容不同会报错并保留原记录。新的返工轮次生成独立记录。
- 每次操作使用独立连接和事务，支持同一数据库的多线程／多进程写入；并发测试包括第一次创建表时的竞争。
- 英文词和中文相邻双字用于关键词匹配。标签匹配权重 3，摘要权重 2，反馈和适用条件权重 1；同分按记录时间、ID 排序。失败经验也参与检索。
- 只返回有匹配的记录，不用无关历史凑足数量。`limit` 为 0–20 的整数，默认 3。当前为小规模课程项目的基线检索，会扫描该身份下的记录，尚非语义检索或大规模索引。

## 内容边界

只接受上述结构化字段，拒绝 `messages/private_chat/approval_parameters/api_key` 等额外字段。常见带标签的密钥、Bearer/Basic 授权、GitHub token、私钥块和带凭据 URL 在写入前脱敏；无法清理的敏感标记会使写入失败。原始错误内容不进入校验异常消息。

调用方仍需先将执行反馈提炼成必要经验。正则脱敏不能识别任意私聊或没有标记的秘密；不得把原始对话塞入 summary。数据库应放在可信运行时目录，不作为 Agent 文件工具输入，也不挂载到其 Docker 工作区。

Graph 根据实际动作生成保守的经验模板，附带经过筛选的独立验收反馈、来源与结果范围；失败／被撤销轮次保留失败状态。当前不是额外调用 LLM 生成策略或改写 Agent 提示词的进化系统，也不自动证明经验正确。

## 主流程生命周期

Gradio 和 CLI 的自然语言对话在生成 Graph 任务时默认写入 `"memory_mode": "on"`。普通问答沿用对话上下文。直接运行已有任务 JSON 时使用文件声明的模式，未声明时为 off。Memory Lab 和批量评测继续显式指定 on/off。on 默认使用 `src.memory`；自定义 provider 仍须来自可信配置。

动态规划前注入 Supervisor 自身经验；Coder／Researcher 执行前和 Verifier 本地／最终验收前，分别按真实 Agent ID 和执行角色检索。确定性短计划不产生虚假的规划注入事件。英文 word frequency 与 text 经验归入同一主题。

`memory.retrieved/context.injected/decision.observed/recorded/error` 事件提供检索 ID、注入摘要哈希、动作类型与写入结果，不能单凭事件声称模型因记忆改变了决策。状态随调度检查点保存；等待人工澄清／审批时不写终态经验。恢复复用原数据库及检索状态，终态写回通过持久化 outbox 和 provider 唯一键去重。

`off` 不加载后端、不检索、不写经验。后端异常只保存错误类型，在网页明确标记该轮不能当作有效记忆效果实验。

## 验证和演示

```bash
python3.13 -m unittest discover -s tests -p test_memory.py -v
python3.13 scripts/role3_memory_demo.py
python3.13 scripts/role3_memory_demo.py --output runs/role3-memory-demo.json
```

专项覆盖跨进程持久化、同角色不同身份、SQL 参数化、重复与冲突、返工轮次、失败反馈、中文检索、相关性排序、内容筛选、并发和可加载 provider。`GraphMemory.context` 的契约测试验证检索与上下文注入；`off` 测试验证其不调用后端。

演示用合成任务 A 的失败／修复经验，在合成任务 B 通过现有 GraphMemory 适配器检索。默认只输出 JSON 并清理临时数据库；模型调用数为 0。它不证明 CLI 的完整接线，也不证明真实模型表现提升。

正式任务的跨对话经验写回、检索和复用过程见 [真实 DeepSeek 闭环实验](evidence/real-deepseek-memory-loop.md)。

## 清理与后续实验

演示及专项测试自动清理临时目录。实际数据库不会被自动删除；重置实验时，先停止使用该数据库的进程，再仅删除自己配置的记忆数据库及其 SQLite 辅助文件，或为下一实验指定新路径。不要删除整个 `runs/`，其中还包括其他运行证据。

Graph 已接入；网页每次对照先保存一条明确标注为人工提供的示例记忆，再冻结初始 SQLite 快照，复制为独立 off/on 数据库。每组实验互不写入另一组。正式效果评估仍需固定模型、预算与任务集，多任务复跑并由岗位 4 复核。
