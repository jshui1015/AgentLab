# Python 执行快照审批

> 文档核对：2026-11-17。默认 risk 模式按审查发现申请审批；all 等非 risk 配置要求每次执行审批。入口、依赖、数据及环境变化会影响快照绑定。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

统一 Graph 的 Coder、局部 Verifier、最终 Verifier 均通过 ToolExecutor 执行 Python。默认 risk 模式按代码审查结果决定是否进入 WAITING_APPROVAL；显式 all 等非 risk 配置要求每次执行审批。无论是否审批，都使用受控执行快照。审批不是对任意 Python 的安全认证；批准的是指定身份、执行轮次、文件快照和受限 Docker 环境的一次执行。

## 绑定与执行

运行时生成私有执行副本，清单覆盖实际挂载的全部代码、依赖、数据和文档，逐项绑定相对路径、大小和 SHA-256，并绑定规范化入口、task/subtask/agent/attempt、验证阶段、不可变镜像 ID、参数、超时、禁网和资源限制。模型不能自行填写绑定。

仅接收工作区内普通 `.py/.txt/.md/.json/.csv` 文件，拒绝符号链接及其他类型；最多 256 个源文件、8 MiB。Git 元数据和 Python 缓存不挂载。审批预览显示入口、代码、清单、实际工作区和环境；长代码会标记截断，应结合完整文件与摘要审查。

恢复时重新生成副本、检查绑定。入口未变但 helpers.py、输入数据、待验收产物、测试脚本或环境变化，都会让旧批准失效并产生新请求，此时不启动 Docker。登记执行后还要核对最终副本，再挂载该副本，避免核对原目录后转而运行已变化的原目录。

容器代码和输入只读。Coder 仅为声明的文档/数据输出提供逐文件可写挂载，成功后回收；Python 代码输出不能设为可写。Verifier 的整个执行副本只读，独立测试写临时文件应使用容器 `/tmp`。镜像根只读、禁网、CPU 1、内存 256 MiB、进程 64、丢弃全部 capabilities，默认超时 30 秒。

## 暂停与恢复

```bash
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID>
# 或 reject --reason "拒绝原因"
python -m src.cli.app resume --run-id <运行ID>
```

Coder 沿用工具循环续执行。Verifier 把工作区、历史、步数、动作和请求 ID 保存到检查点；验证目录跨进程保留。局部验收使用 `local_verifier` 阶段，保存已完成的 Coder 结果，恢复后继续验收；最终验收使用 `final_verifier`。未批准反复恢复继续等待同一请求，不增加工具步骤或 attempt。

拒绝作为真实失败工具结果交回 Agent，未执行的测试不能被判定为通过。已完成的审批复用执行记录；RUNNING/UNKNOWN 现场禁止自动重跑。成功测试后若文件继续变化，Verifier 不能沿用旧测试结论通过验收，须重新测试和审批。运行事件使用真实 Verifier 身份及阶段记录请求，局部验收仍属于原节点同一 attempt。

## 验证

- `python -m unittest tests.test_python_execution_approval -v`：通过真实 CLI/SQLite/Graph 的跨进程测试，模型响应与容器启动器可控。三条入口分别覆盖批准、拒绝、入口/依赖/输入/环境变化，Verifier 另外覆盖产物变化；检查新批准执行一次、等待重复恢复、原轮次和完成后指标不变。
- `PYTHONPATH=. python scripts/python_snapshot_docker_acceptance.py`：真实 Docker 验证代码只读、声明产物可写与回收、同一批准复用执行记录。
- 真实 HKGAI 最小堆运行及审批记录见 `docs/evidence/real-python-execution-approval.json`。

旧单 Agent/team 诊断入口仍使用历史 runner API；本次统一审批覆盖的是统一 CLI 的 Graph 执行与两种 Verifier。历史诊断入口不能作为本策略的安全验收入口。

## 本次真实验收结果

运行 `532695813ebb426085cee4b486a2ba73` 已 SUCCEEDED，6 个节点均为 attempt 1、返工 0。真实 HKGAI 在 Coder 自测、局部 Verifier 独立测试和最终 Verifier 独立测试前均触发审批，批准后分别从新进程恢复。共 7 次 Python 执行，每条审批只有一条成功执行记录；另有 3 次临时自测脚本删除审批。

逐条再次调用原 Python 批准，均返回原 execution_id；完成后再执行 CLI resume，无新增执行，全部指标与已完成 timing 保持一致。任务交付 heap.py、test_heap.py、README.md，unittest 实际运行 22 项测试。测试报告脚本成功写入声明的 test_run_report.txt，证明只读代码挂载与声明产物回收可同时工作。

本次全量 280 项回归通过；之后补充的 1 项边界测试含 5 类拒绝场景，也通过。跨进程验收在一个测试中覆盖 20 组场景，使用可控模型及容器启动器；真实 HKGAI 和真实 Docker 的结果单独保存在证据文件，不将替身结果当作联网实测。

总耗时包含审批服务额度不足时的暂停等待，因此明显大于活跃执行耗时；该现场保留实际时间，没有扣除人工或服务等待。
