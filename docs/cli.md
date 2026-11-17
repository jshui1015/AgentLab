# 统一 CLI

> 文档核对：2026-11-18。统一入口除 run/status/resume/metrics/chat/requests/answer/approve/reject 外，还注册 create-scenario/conversations/messages/send。发送参数使用 --text；群聊任务使用 --start-task。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

从项目根目录运行，无需新增 Python 依赖。统一入口调用 `src.application` 的运行、聊天和人工请求接口，参数解析和终端展示分别放在 `src/cli/runs.py`、`src/cli/formatting.py`。

```bash
# 按 LLM_PROVIDER 调用真实模型 / Docker，消耗 API 额度；同步运行到完成或退出
python -m src.cli.app run --task tasks/python_heap.json --max-revisions 1

# 将占位符替换成返回的 32 位小写十六进制运行 ID
python -m src.cli.app status --run-id <运行ID>
python -m src.cli.app metrics --run-id <运行ID>
python -m src.cli.app resume --run-id <运行ID>
```

`run` 省略 `--task` 时默认使用 `tasks/word_count.json`，返工预算默认 1。也可使用 `python -m src.cli`。`python -m src.cli.graph --task ...` 和 `--resume ...` 保持可用。

## 状态

`status` 显示整体状态、检查点阶段、是否允许恢复，以及各子任务的 ID、角色身份、状态、累计执行次数、声明输入和输出。默认执行角色包括 researcher、coder、verifier；自定义团队显示实际成员 ID。

不安全现场显示阶段（例如 `handler:<子任务ID>`）和人工核查提示；恢复会拒绝自动重放。整体错误和当前失败节点的错误摘要会展示，不输出私聊正文或完整审计记录。

状态只是最后保存的快照，不代表进程仍在运行。“允许恢复”表示检查点处于安全边界；实际恢复仍检查写锁等条件。

缺少检查点但存在有效 `graph.json` 时仍可查询；此时明确显示不能恢复。没有任何快照、文件损坏或运行 ID 非法时，输出错误并返回非零退出码，不创建新运行目录或数据库。

## 指标

`metrics` 显示：

- 节点总数和成功、失败、取消、等待节点数。
- 子任务完成率由应用层计算：成功节点数 / 终态节点数。终态包括 `SUCCEEDED`、`FAILED`、`CANCELLED`；等待、运行中和尚未就绪的节点不进入分母，没有终态节点时显示 `N/A`。委派节点按相同状态规则计数。
- 所有节点累计执行次数和整张图返工次数。
- 匹配当前快照的单次进程耗时；未采集或报告过期时显示 `N/A`。
- 显示跨恢复总耗时、累计活跃执行耗时、人工等待耗时；任务未结束时总耗时为 `N/A`，历史检查点缺少计时字段时新字段均为 `N/A`。

等待节点按 `WAITING_*` 统计，包含等待人类、审批和依赖，不包含尚未就绪的 `PENDING` 节点。执行次数统计进入节点处理器的次数，不是工具调用次数。

`status`、`metrics` 不读取模型配置、不调用任何模型、不修改运行目录。

## 退出码

| 退出码 | 含义 |
| --- | --- |
| 0 | 查询成功；或运行/恢复返回 SUCCEEDED、WAITING_APPROVAL、WAITING_HUMAN |
| 1 | 任务运行失败、取消或返回其他非正常完成/暂停状态 |
| 2 | 参数或应用异常，例如缺少 `--run-id`、运行不存在、检查点损坏或不安全恢复 |
| 130 | 用户中断 |

成功查询到失败任务时，查询命令仍返回 0；任务失败状态在输出中展示。

## 当前范围

本版提供运行、状态、指标、安全恢复、聊天和人工请求命令。`requests / answer / approve / reject` 已接入岗位 2 服务，仅查询或保存决定；Graph 已支持明确的审批等待与原动作恢复；未知执行现场仍需人工核查。详见 [人工请求说明](human-requests.md)。

测试：`python -m unittest tests.test_cli_app -v`；持久化快照与异常验收：`python -m unittest discover -s tests -p test_cli.py -v`。测试使用临时 SQLite 和图报告，覆盖正常输出、错误路径、只读查询、命令分派和旧入口兼容，不调用真实模型。

## 自由对话

`python -m src.cli.app chat` 启动使用已配置提供商的连续对话，可通过 `--session-id` 继续历史会话，并在聊天中显式使用 `/run` 调用现有任务。详细命令与边界见 [聊天说明](chat.md)。

## Graph 运行消息

`conversations / messages / send` 已支持运行级群聊和私聊，CLI 身份固定 `human:user`。默认团队创建人类群聊及四个私聊，自定义团队按实际成员创建私聊；旧运行不自动迁移。发送只在安全检查点且运行锁可用时保存，不会自动唤醒 Agent。详见 [运行消息说明](run-messaging.md)。

`run --workers 1..4` 控制独立节点并行上限，默认 2；恢复沿用检查点配置。明确的小型算法自动采用两节点短流程。详见[Graph性能](graph-performance.md)。
