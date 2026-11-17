# 检查点事件与跨恢复指标

> 文档核对：2026-11-18。计数来自 attempt_count/revisions，事件用于解释执行。历史无 timing 的跨恢复字段返回 None、界面显示 N/A；不是零耗时。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

`checkpoint.sqlite` 中同一JSON快照新增 `run_events` 与 `timing`，与节点、attempt_count、revisions、continuations使用同一次SQLite提交。保留原 `events` 字段及旧报告结构。

RunEvent新增seq，创建时固定ID与递增序号，恢复后从最大序号继续。事件包括task.started/finished、subtask.attempt.started/finished、human.requested/resolved、run.resumed和revision.started。暂停不结束任务或当前轮次；未回复多次恢复只增加run.resumed，不重复请求或尝试。返工事件在revisions递增的同一快照中保存，附revision_no及受影响节点ID。

人工决定仍由answer/approve/reject写入既有approval.sqlite。Graph恢复时读取真实决定与resolved_at，并按request_id补记human.resolved；事件不复制回复、问题正文、动作参数或其他敏感内容。CLI不承担双库更新。

任务开始覆盖Graph规划及执行，task.finished在最终状态及交付物发布结果确定后保存。已完成运行再次恢复仍记录run.resumed，但保留原task.finished的ID、完成时间及终态耗时。

## 指标

```bash
python -m src.cli.app metrics --run-id <运行ID>
```

| 字段 | 口径 |
| --- | --- |
| total_elapsed_seconds | UTC完成时间减首次开始时间，包含人工等待及进程停止；未结束为None |
| active_elapsed_seconds | 各进程monotonic增量累计，读取最近成功保存的值；强制终止后未保存部分不补估 |
| human_wait_elapsed_seconds | 从首次进入人工等待到数据库resolved_at，尚未解决则截至该快照保存时刻 |
| process_elapsed_seconds | 保留原有单次进程耗时；不安全现场不冒用旧进程报告 |
| cumulative_elapsed_seconds | 为兼容已有调用方，别名指向active_elapsed_seconds |

三种新耗时及计数从同一检查点快照读取，metrics查询不调用模型、不写入运行目录、不读取审批库补算。人工提交决定后，需Graph恢复补记才会反映在快照中。未回复时短暂恢复检查请求也属于进程活跃时间，同时仍处于人工等待区间，因此这两种时长并非始终互斥，不能普遍用总时长减去两者来推算重启间隔。

执行次数直接求和当前节点attempt_count，返工次数直接读取revisions；不从事件或失效历史再次累计。完成率按子任务ID的最终状态：成功/(成功+失败+取消)，无终态为None；等待节点单列。历史检查点无timing时不推测跨恢复时间，新字段None，CLI显示N/A，计数与旧单进程耗时继续可读。

## 自动化验收

`python -m unittest tests.test_run_events -v`

可控UTC与monotonic时钟：执行10秒暂停、20秒和30秒未回复恢复、40秒回答、60秒延迟恢复、65秒完成、100秒再次恢复。断言总耗时65秒、活跃15秒、人工等待30秒，事件序号连续、请求/解决各一次、Coder轮次始终1、已完成恢复耗时不变。另测单轮返工重跑两个Coder但revisions仅1、旧检查点N/A，以及强制停止只计到最近检查点。此类精确计时测试不用真实模型；另行运行真实HKGAI澄清任务验收业务链路。

## 本次验收结果

- 可控时钟、强制中断、历史兼容、单轮多节点返工4项测试通过；另有应用层发布失败终态冻结回归通过。
- 该版本的全量回归通过；测试数量不作为当前提交的最新统计。
- 真实HKGAI运行 `53d3fc608d314f998de467557aa93dcb` 主动澄清、两次未回答恢复、CLI回答后新进程继续、最终完成及完成后恢复均通过，Coder轮次保持1，请求及解决事件各1条，序号连续，task.finished和终态指标不变。
- 实测摘要：[real-hkgai-run-events.json](evidence/real-hkgai-run-events.json)。
