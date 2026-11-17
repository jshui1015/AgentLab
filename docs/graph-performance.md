# Graph 短流程与独立节点并行

> 文档核对：2026-11-17。结构化协作要求优先于算法关键词；显式 Researcher/依赖/分开交付及 uncertain 不能被短流程覆盖。自定义团队不启用默认确定性短计划。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

先减少简单任务模型往返，再并行有实际独立工作的复杂任务。所有运行仍通过原 ToolExecutor、工作区和审批恢复流程，不以跳过独立验收换取速度。

## 简单算法

`src/orchestration/planning.py` 优先按结构化 planning 约束筛选单 Coder 任务，再通过 Python 产物、文件数量与权限限制构造确定性计划；旧 JSON 无 planning 时保留兼容判断。满足条件时生成：一个 Coder 同时负责实现、配套测试和说明，一个最终 Verifier 独立验收。短流程仅授予文件读写、执行与澄清等必要工具，不为未要求的 Git、联网或清理动作申请额外审批。明确需要这些操作的任务回到普通规划。没有规划模型请求，也没有仅为 accept_task 的协商请求；运行事件记录 negotiation.skipped，明确这是程序分配而非模型接受。仍可在执行中 request_clarification，权限与审批策略不变。

只对带 Python 交付、文件数量有限且没有联网、GitHub、部署、数据库、界面等复杂要求的任务使用短计划；其他任务保留模型规划。计划、planning_mode、并行上限及是否只做最终验收保存到检查点。恢复沿用已保存选择，不重新规划或接受任务。符合既有条件的单 Coder 任务继续跳过重复局部验收；strict/all 执行审批配置不因短流程而放宽。

## 一次测试执行

Verifier 在同一独立脚本中合并边界、随机对拍和交付测试套件。直接 import 交付测试模块，以 `unittest.TestLoader().loadTestsFromModule()` 加载；合并到 TestSuite 后使用 TextTestRunner，并断言 result.wasSuccessful()。不要为普通单元测试启动子进程或额外容器。

用户原始需求未要求命令行行为时，Verifier 写测试阶段会拒绝 subprocess 导入并说明直接加载方式；明确要求 CLI/stdin/stdout/退出码时保留相应检查和原审批。标准 unittest.TestSuite 纳入已有 risk 模式的受控成员集合；网络、子进程、文件写入和反射风险限制保持原规则，all 模式仍审批每次执行。测试失败后允许修正并重测，不能用“一次”限制掩盖失败。

Docker 只回收实际发生变化的声明输出，未使用的空挂载占位文件不回收。因此“先运行测试，再首次写 README”不会因占位文件而错误触发覆盖审批。批准仍绑定输出的存在状态与摘要。

## 缩减上下文

- Coder 接收本节点目标、验收条件、声明产物、必要人类消息及简短上游结论；当前需求追踪还保留原始需求和澄清及其适用范围，不能再假定上下文一定没有 original_goal。避免递归携带上游执行历史和源码。
- Verifier 必须核对原始整体需求；仅将其声明文件中不超过单文件 12,000 字符、合计 24,000 字符的完整正文预取到首轮上下文。超限文件仍用 read_file，不截断后冒充完整文件。
- 审批决定和澄清回答以结构化事实保留，不丢掉拒绝原因或人类排序规则。消息按当前节点过滤并限量展示；完整消息仍可在运行记录查询。
- 模型请求中的旧写文件正文用摘要替代，较早大工具输出限长；最近历史、当前任务和最新结果保留。只处理发给模型的副本，检查点和工具事件不删除原文。
- HKGAI 的 JsonAgent 首轮使用结构化 JSON 输出。每次 write_file 只交一个文件，长代码先提交精简实现，再分别提交测试和说明。已有有限格式/空响应/截断恢复保留，不自动重跑完整任务。

## 复杂任务并行

```bash
python -m src.cli.app run --task tasks/example.json --workers 2
# 排查或对照时使用串行
python -m src.cli.app run --task tasks/example.json --workers 1
```

默认最大并行数为 2，范围 1～4；也可设 AGENTLAB_GRAPH_WORKERS。resume 使用检查点内的值。底层 GraphScheduler 默认仍为串行，仅应用层已验证文件契约的处理器可以加入并行。

只有依赖已完成、彼此无依赖、输出不冲突、没有父子委派关系的节点才能进入同一批。Coder 工作区和验证目录按 task/node/attempt 隔离，模型实例不共享对话历史；并行 Researcher 与局部 Verifier 使用独立客户端。最终 Verifier 必须等待所需依赖和产物齐全。执行事件 execution.parallel_batch 记录实际批次。

主线程独占协商、调度状态、事件序号与检查点更新。工作线程只运行处理器，返回结果后由主线程保存；线程内进度观察器通过 ContextVar 副本传递。返工在整批完成后处理，避免失效仍在运行的分支。

某节点等待人工时，等待本批其他在途节点退出并保存后，才形成安全暂停。已成功分支不会随恢复重跑；多个人工请求各自保留原轮次。并行执行中断时保留 parallel:... 不安全检查点，禁止猜测结果后自动重放。已有 UNKNOWN 机制仍有效。嵌套委派保留串行行为。

## 验证

```bash
python -m unittest tests.test_graph_performance -v
python -m unittest discover -s tests -v
python -m src.cli.app run --task tasks/fibonacci.json
# 记录真实模型与容器调用数
python scripts/real_graph_performance.py --task tasks/fibonacci.json
```

专项用屏障证明两个处理器确实同时在途，而非仅按顺序返回；检查最终依赖等待、工作区隔离、主线程保存、多个人工暂停、同轮恢复、中断禁止重放、共享输出/依赖不并行及失败传播。模型调用计数检查短流程不调用规划和 accept_task 模型。上下文测试检查原始历史、澄清事实及未授权文件不被破坏。

真实 HKGAI 与 Docker 的短流程记录见 [real-short-algorithm-performance.json](evidence/real-short-algorithm-performance.json)。调用数和耗时是单次开发验收观察，不是固定评测集的统计提升。版本证据包含提交 SHA、dirty 标记和源码摘要；dirty 工作区不冒充已冻结的提交。

## 本次真实观察

最终短流程运行 `07634d089b2746118edfba855a548403` 为 SUCCEEDED：两个节点各 attempt 1，返工 0，模型请求 8 次（Coder 5、Verifier 3），Docker 2 次（每阶段一次），活跃约 17.06 秒，无人工等待。完成后再次恢复，计数和终态 timing 保持不变。独立 Verifier 首轮直接使用程序预取的声明文件，没有逐个 read_file 模型往返。

开发期 12 次模型请求、24.41 秒的成功观察和其他失败/暂停现场已列入证据 development_runs；未按同一冻结版本的正式对照成绩合并。并行正确性由专项屏障、私有工作区与恢复测试验证，未将其宣称为复杂真实 HKGAI 任务的吞吐量基准。

最终验证：性能专项 13 项、全量 316 项均通过。`scripts/real_graph_performance.py` 保留每次运行的调用计数、耗时和源码版本标识；遇到审批只记录暂停，不自动批准。
