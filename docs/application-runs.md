# 公共运行应用接口

> 文档核对：2026-11-17。当前 start_run 接受 max_revisions=None 及关键字 on_started/max_workers/group_origin/scenario_roles；默认预算按任务配置处理。团队调用与普通调用共用运行和恢复接口。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

`src.application.runs` 为 CLI 和 Gradio 提供同步、可直接调用的 Python 接口，不启动其他 Python 进程，不依赖 CLI 模块，也不输出终端文本。真实执行仍由 Docker 子进程完成。

```python
from src.application.runs import (
    start_run, get_run_status, resume_run, get_run_metrics,
)

result = start_run("tasks/python_heap.json", max_revisions=1)
run_id = result["run_id"]
status = get_run_status(run_id)
metrics = get_run_metrics(run_id)
# 需要继续已有任务时：
# result = resume_run(run_id)
```

## 启动和恢复

- `start_run(task_path, max_revisions=None, *, on_started=None, max_workers=None, group_origin=None, scenario_roles=None)`：相对路径按项目根目录解析；复用原动态图规划、协商、执行、验收、返工和发布逻辑。预算只接受整数 0–3。按 LLM_PROVIDER 调用真实模型，执行代码时使用 Docker。
- `resume_run(run_id)`：读取原检查点的任务、计划和预算，不重新规划，跳过已完成节点。执行前检查 `phase=safe`；不安全现场抛出 `RecoveryRequired`，不覆盖旧报告、不自动重复执行。
- 返回原图结果字典，并增加 `run_id`、`workspace`。结果可 JSON 序列化。
- 配置、路径、预算、锁冲突等准备错误抛出 `ValueError` / `OSError`；执行中的常规错误沿用原入口的 `status="FAILED"` 和错误记录。中断向调用方传播，保留最后检查点。
- 启动与恢复的写锁覆盖执行和报告发布；Windows 使用 `msvcrt`，Linux/macOS 使用 `fcntl`。报告通过临时文件替换发布。

`python -m src.cli.graph` 保留原参数，直接调用以上函数。Agent 创建和执行循环已提取至 `src/orchestration/runtime.py`，`src.cli.main` 保留原函数导入供旧调用方使用。

## 状态查询

`get_run_status(run_id)` 只读取 `checkpoint.sqlite` 和 `graph.json`，不加载密钥、不调用模型、不创建数据库。

| 返回字段 | 含义 |
| --- | --- |
| `run_id` / `task_id` / `workspace` | 运行标识和目录 |
| `status` | 最新持久化快照的整体状态 |
| `subtasks` | 节点状态及累计 `attempt_count` 等字段 |
| `revision_count` | 图共享返工次数 |
| `checkpoint_phase` | 检查点阶段；无检查点时为 `None` |
| `can_resume` | 检查点是否处于安全边界，不代表当前没有其他写进程 |
| `requires_review` | 是否处于不允许自动重放的执行现场 |
| `source` | 节点快照来自 `checkpoint` 或 `graph` |
| `process_elapsed_seconds` | 与当前节点快照匹配的报告进程耗时，否则为 `None` |
| `error` | 匹配报告中的整体错误，没有时为 `None` |
| `node_errors` | 当前失败节点的错误或验收反馈摘要，以节点 ID 为键 |

节点和返工计数优先使用检查点。报告与检查点节点、返工计数一致且位于安全边界时，采用报告的最终状态、错误与耗时；否则由检查点节点状态汇总，避免旧成功报告遮盖新的中断现场。没有检查点时可以查询仅有 `graph.json` 的失败运行。

`RUNNING` 表示最后保存的运行状态，不证明进程仍存活。查询不负责进程存活检测。规划阶段可能只有空检查点，此时抛出“尚无可查询快照”；文件损坏和运行 ID 不匹配会明确报错。

## 指标查询

`get_run_metrics(run_id)` 基于同一状态快照返回：

| 字段 | 口径 |
| --- | --- |
| `node_count` | 当前图全部节点数，含委派、失败和取消节点 |
| `node_status_counts` | 各状态的节点数；未出现的状态不列出 |
| `terminal_node_count` | 成功、失败、取消的节点总数，不包含等待或其他非终态节点 |
| `succeeded_node_count` | 成功节点数 |
| `completion_rate` | 成功节点数 / 终态节点数；分母为零返回 `None` |
| `execution_count` | 所有节点累计 `attempt_count` 之和，包含返工执行 |
| `node_execution_counts` | 节点 ID 到累计执行次数的映射 |
| `revision_count` | 整张图的返工次数，不能由节点重跑次数相加替代 |
| `process_elapsed_seconds` | 匹配报告的本次进程耗时 |
| `total_elapsed_seconds` | UTC完成时间减首次启动时间；未结束或历史未知为None |
| `active_elapsed_seconds` | 各进程单调时钟增量的持久化累计 |
| `human_wait_elapsed_seconds` | 人工等待到真实决定resolved_at；未解决截至当前快照 |
| `cumulative_elapsed_seconds` | 兼容别名：同active_elapsed_seconds，旧检查点为None |

执行次数指进入节点处理器的次数，包含已开始但被中断的尝试，不是工具调用次数。协商拒绝可使节点失败但执行次数保持 0。失效结果历史只作审计，不再次加入累计次数。

## 验证

```bash
python -m unittest discover -s tests -p test_application_runs.py -v
python -m unittest discover -s tests -p test_checkpoints.py -v
```

应用接口测试使用真实调度器、SQLite 和文件交接，替换模型和工具执行，无需真实 API 或 Docker。完整测试集仍含需要 Docker 的集成用例。

统一命令行使用方法见 [CLI 说明](cli.md)。

`start_run` 可选关键字 `on_started(run_id)` 在执行前通知调用方，用于聊天保存运行链接。Graph 的 Coder 工具和审批等待现已接入，详见 [Graph HITL](graph-hitl.md)。

运行消息层通过 `get_run_workspace(run_id)` 和 `read_run_checkpoint(run_id)` 获取已校验目录及只读快照，不再访问私有目录字段。用法见 [运行消息说明](run-messaging.md)。

事件及耗时的完整口径见[检查点事件与跨恢复指标](run-events-metrics.md)。

任务配置可选 `permission_policy.fetch_url`，用于按任务限制抓取并逐次审批；策略随 Task 持久化，恢复不读取原 JSON 的新版本。配置和范围见[一次性权限](one-action-permissions.md)。
