# 岗位4交接：跨恢复指标与真实Git审批复测

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

本次2条路径均使用真实HKGAI、真实Graph/CLI/ToolExecutor及本地bare Git远端，未模拟模型回复，未写入外部GitHub。脚本：`python scripts/real_git_metrics_acceptance.py`。为避免覆盖历史测试仓库，脚本拒绝复用已存在的`runs/git-metrics-acceptance/{approve,reject}.git`；复跑前应审阅保留旧证据，再另选独立远端目录。任务配置：`tasks/git_metrics_approval.json`。该历史复测模型使用本地AI_REVIEW_*配置；当前新运行由 LLM_PROVIDER 选择提供商，额度/token用量未采集。

## 字段口径（application.runs.get_run_metrics）

| 字段 | 类型 | 岗位4展示与评测口径 |
| --- | --- | --- |
| execution_count | int | 当前节点attempt_count之和，不叠加事件或失效历史 |
| node_execution_counts | dict[str,int] | 按子任务ID的累计尝试次数，审批/澄清恢复不加轮次 |
| revision_count | int | 调度器revisions；同轮重跑多个节点仍只加1 |
| node_count / node_status_counts | int / dict | 当前子任务ID的最终状态统计 |
| terminal_node_count | int | SUCCEEDED+FAILED+CANCELLED |
| succeeded_node_count | int | SUCCEEDED |
| completion_rate | float或None | succeeded/terminal；分母0为None；等待节点单列，不计分母 |
| total_elapsed_seconds | float或None | UTC完成减首次启动，含人工等待及进程停止；未完成为None |
| active_elapsed_seconds | float或None | 各进程monotonic增量，在同一检查点累计；强制结束最多计到最近成功保存点 |
| human_wait_elapsed_seconds | float或None | 首次进入人工等待到审批库resolved_at；未解决截至快照保存时间 |
| process_elapsed_seconds | float或None | 当前单进程耗时，不替代跨恢复耗时 |
| cumulative_elapsed_seconds | float或None | 兼容别名，同active_elapsed_seconds；不要误当总墙钟耗时 |

三个跨恢复指标从同一SQLite快照的timing读取。只读metrics不调用模型、不写入运行目录。历史检查点无timing，新字段返回None，终端/UI显示N/A，导出JSON保留null；绝不能转换成0或用旧单进程耗时冒充。历史计数和可获得的单进程耗时继续展示。rate分母0也显示N/A。人工提交回答/决定后，必须Graph恢复补记，快照才会反映resolved_at。人类等待期间的短暂恢复检查也消耗活跃时间，两者可能短暂重叠，不应强制要求total=active+human_wait。

## 事件

同一checkpoint.sqlite JSON快照原子保存run_events、节点、revisions和continuations，保留旧events。run_events用RunEvent+seq，ID固定、seq递增；恢复从最大seq继续。task.started/finished各一次（暂停不结束）；subtask.attempt.started/finished只反映真实轮次；human.requested/resolved按request_id去重；run.resumed每次成功恢复一条；revision.started带revision_no及受影响节点ID。事件仅保存请求标识、类型、状态、时间，不复制回复或敏感动作参数。answer/approve/reject只写原审批库，由恢复补记，CLI不承担双写。

## 本次真实样例

| 路径 | run_id | 状态 | 总耗时秒 | 活跃秒 | 人工等待秒 | 远端提交 |
| --- | --- | --- | ---: | ---: | ---: | --- |
| approve | 74fb9721902a4561b2574133ed9cd952 | SUCCEEDED | 27.698582 | 25.091948 | 2.390968 | 有 |
| reject | ea1adcbbdd4a4813bfd7b25891b66126 | SUCCEEDED | 24.507051 | 21.973260 | 2.335973 | 无 |

两条路径均：人工请求/解决事件各1条；resolved_at与审批数据库一致；Coder执行轮次1；返工0；重复恢复不改写task.finished的ID/时间、不改变三种终态耗时及计数。reject后的SUCCEEDED表示遵从拒绝、未推送而完成本地报告，不能在评测里当作推送成功。

原始结构化证据：`docs/evidence/real-git-approval-metrics.json`。此前真实澄清样例：`docs/evidence/real-hkgai-run-events.json`；精确时钟65/15/30秒、单轮多节点返工、旧检查点N/A及强制停止测试：`tests/test_run_events.py`。指标说明：`docs/run-events-metrics.md`。上次全量271项通过是既有确定性回归记录；本次新增结果是这2条真实Git审批复测，不把两者合并宣称全量真实模型测试。

## 版本与可用性

基线commit：`8250148c009d33589fb7a37c9dac2d8dd4464bbb`。本次代码/配置/证据仍在工作区，未提交、未创建PR、未合并；请勿记为已合并。以下SHA-256用于定位实际被测文件，等待代码提交后应补commit/PR并在岗位4环境复现。

```json
{
  "base_commit": "8250148c009d33589fb7a37c9dac2d8dd4464bbb",
  "changes_committed": false,
  "file_sha256": {
    "src/orchestration/run_events.py": "e14912a8862e4234f7d51b8a1768027bb5c4b9e1b3abef3953469f05046db41f",
    "src/orchestration/scheduler.py": "7d5a15363843124484f419116a1d6b1459d2b6e982b4726d9ba7622167635e5c",
    "src/application/runs.py": "8b6cf4143869c7ff5e582ef37380327ee3a7aa15db9b95940008667fa956dabd",
    "src/cli/formatting.py": "f160811388602324dca3c39103d0eaa698e124fd6085e76826840e9d678ea456",
    "scripts/real_git_metrics_acceptance.py": "d6c93c853f49069e6e7546711bae2eaf583b7d9df81375537350c3764c8f8f02",
    "tasks/git_metrics_approval.json": "3e450bc291d7f1f580970660bbc2544923c911fa896696048f762da58282dbce"
  }
}
```

## 可跨机器读取的本次原始证据

```json
{
  "real_hkgai": true,
  "git_remote": "local bare test repositories, no GitHub writes",
  "scenarios": [
    {
      "decision": "approve",
      "run_id": "74fb9721902a4561b2574133ed9cd952",
      "request_id": "e7405508825149f8851031d8a3285f89",
      "metrics": {
        "run_id": "74fb9721902a4561b2574133ed9cd952",
        "status": "SUCCEEDED",
        "node_count": 2,
        "node_status_counts": {
          "SUCCEEDED": 2
        },
        "terminal_node_count": 2,
        "succeeded_node_count": 2,
        "completion_rate": 1.0,
        "execution_count": 2,
        "node_execution_counts": {
          "coder-1": 1,
          "verifier-1": 1
        },
        "revision_count": 0,
        "process_elapsed_seconds": 13.23176052799954,
        "cumulative_elapsed_seconds": 25.09194759899856,
        "total_elapsed_seconds": 27.698582,
        "active_elapsed_seconds": 25.09194759899856,
        "human_wait_elapsed_seconds": 2.390968
      },
      "run_events": [
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "task.started",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "e0be0294ddd64856af39bb9e026b0856",
          "created_at": "2026-11-13T06:17:06.157458+00:00",
          "schema_version": "1.0",
          "seq": 1
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.started",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1
          },
          "id": "cc22c8313e6341678d7810e73d4681dd",
          "created_at": "2026-11-13T06:17:14.294835+00:00",
          "schema_version": "1.0",
          "seq": 2
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "human.requested",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "e7405508825149f8851031d8a3285f89",
            "request_type": "approval",
            "status": "PENDING",
            "attempt": 1
          },
          "id": "7b4fbf2dc96f44cbaf2e016d288c0bd0",
          "created_at": "2026-11-13T06:17:17.325247+00:00",
          "schema_version": "1.0",
          "seq": 3
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "c7624e4a988f450c8c440dccd0cb8309",
          "created_at": "2026-11-13T06:17:18.280403+00:00",
          "schema_version": "1.0",
          "seq": 4
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "970b9912933748e7b5d6aaaff78d2aaa",
          "created_at": "2026-11-13T06:17:20.640863+00:00",
          "schema_version": "1.0",
          "seq": 5
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "human.resolved",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "e7405508825149f8851031d8a3285f89",
            "request_type": "approval",
            "status": "APPROVED",
            "attempt": 1,
            "resolved_at": "2026-11-13T06:17:19.716215+00:00"
          },
          "id": "3146341e6ece40f9a84f5aaab65f7604",
          "created_at": "2026-11-13T06:17:19.716215+00:00",
          "schema_version": "1.0",
          "seq": 6
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.finished",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "ac7aa3e1fef948bd9a917d8b4ccaceee",
          "created_at": "2026-11-13T06:17:28.698255+00:00",
          "schema_version": "1.0",
          "seq": 7
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.started",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1
          },
          "id": "bc0e00438fb346cf9aca3604a3446459",
          "created_at": "2026-11-13T06:17:29.688554+00:00",
          "schema_version": "1.0",
          "seq": 8
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.finished",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "dc4018fd783547a08c093892532af576",
          "created_at": "2026-11-13T06:17:33.763305+00:00",
          "schema_version": "1.0",
          "seq": 9
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "task.finished",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {
            "status": "SUCCEEDED"
          },
          "id": "49fdad35365943098ee66069d2535816",
          "created_at": "2026-11-13T06:17:33.856040+00:00",
          "schema_version": "1.0",
          "seq": 10
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "9af199d1cae64e8d89ca9660edab3147",
          "created_at": "2026-11-13T06:17:34.724314+00:00",
          "schema_version": "1.0",
          "seq": 11
        }
      ],
      "resolved_at": "2026-11-13T06:17:19.716215+00:00",
      "remote_has_commit": true,
      "terminal_metrics_preserved": true,
      "task_finished_preserved": true
    },
    {
      "decision": "reject",
      "run_id": "ea1adcbbdd4a4813bfd7b25891b66126",
      "request_id": "54c0f62c2b17426292c2e5d98cf39a67",
      "metrics": {
        "run_id": "ea1adcbbdd4a4813bfd7b25891b66126",
        "status": "SUCCEEDED",
        "node_count": 2,
        "node_status_counts": {
          "SUCCEEDED": 2
        },
        "terminal_node_count": 2,
        "succeeded_node_count": 2,
        "completion_rate": 1.0,
        "execution_count": 2,
        "node_execution_counts": {
          "coder-1": 1,
          "verifier-1": 1
        },
        "revision_count": 0,
        "process_elapsed_seconds": 7.88918765499966,
        "cumulative_elapsed_seconds": 21.973259634999522,
        "total_elapsed_seconds": 24.507051,
        "active_elapsed_seconds": 21.973259634999522,
        "human_wait_elapsed_seconds": 2.335973
      },
      "run_events": [
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "task.started",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "6282a29f00734e8d8744d60e4bcde920",
          "created_at": "2026-11-13T06:17:35.752274+00:00",
          "schema_version": "1.0",
          "seq": 1
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.started",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1
          },
          "id": "a77d7cd5145348d1b71f77e562b05185",
          "created_at": "2026-11-13T06:17:46.726620+00:00",
          "schema_version": "1.0",
          "seq": 2
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "human.requested",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "54c0f62c2b17426292c2e5d98cf39a67",
            "request_type": "approval",
            "status": "PENDING",
            "attempt": 1
          },
          "id": "0f012cbbc96145788eec5eded9ecd556",
          "created_at": "2026-11-13T06:17:49.275935+00:00",
          "schema_version": "1.0",
          "seq": 3
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "1d65e9dcd74f48d1a5d389cac5a2d284",
          "created_at": "2026-11-13T06:17:50.344044+00:00",
          "schema_version": "1.0",
          "seq": 4
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "491a3be8df1f4279b9baf82cde0e6993",
          "created_at": "2026-11-13T06:17:52.382491+00:00",
          "schema_version": "1.0",
          "seq": 5
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "human.resolved",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "54c0f62c2b17426292c2e5d98cf39a67",
            "request_type": "approval",
            "status": "REJECTED",
            "attempt": 1,
            "resolved_at": "2026-11-13T06:17:51.611908+00:00"
          },
          "id": "66a59e50105843418cd647c9e63a6c0e",
          "created_at": "2026-11-13T06:17:51.611908+00:00",
          "schema_version": "1.0",
          "seq": 6
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.finished",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "010390a0de53402582fa382de3ce331c",
          "created_at": "2026-11-13T06:17:55.222490+00:00",
          "schema_version": "1.0",
          "seq": 7
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.started",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1
          },
          "id": "0a6818cc130f4375a405bcc0a7a8f177",
          "created_at": "2026-11-13T06:17:57.134790+00:00",
          "schema_version": "1.0",
          "seq": 8
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.finished",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "1bccca05b5874c52b8ddb469008f4a35",
          "created_at": "2026-11-13T06:18:00.161940+00:00",
          "schema_version": "1.0",
          "seq": 9
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "task.finished",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {
            "status": "SUCCEEDED"
          },
          "id": "ae48f1e9c38e4f8db6189c5e9de7ee5b",
          "created_at": "2026-11-13T06:18:00.259325+00:00",
          "schema_version": "1.0",
          "seq": 10
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "4d0c5b67c5ae45ccb7e4e7a404eb414b",
          "created_at": "2026-11-13T06:18:01.085197+00:00",
          "schema_version": "1.0",
          "seq": 11
        }
      ],
      "resolved_at": "2026-11-13T06:17:51.611908+00:00",
      "remote_has_commit": false,
      "terminal_metrics_preserved": true,
      "task_finished_preserved": true
    }
  ],
  "version": {
    "base_commit": "8250148c009d33589fb7a37c9dac2d8dd4464bbb",
    "changes_committed": false,
    "file_sha256": {
      "src/orchestration/run_events.py": "e14912a8862e4234f7d51b8a1768027bb5c4b9e1b3abef3953469f05046db41f",
      "src/orchestration/scheduler.py": "7d5a15363843124484f419116a1d6b1459d2b6e982b4726d9ba7622167635e5c",
      "src/application/runs.py": "8b6cf4143869c7ff5e582ef37380327ee3a7aa15db9b95940008667fa956dabd",
      "src/cli/formatting.py": "f160811388602324dca3c39103d0eaa698e124fd6085e76826840e9d678ea456",
      "scripts/real_git_metrics_acceptance.py": "d6c93c853f49069e6e7546711bae2eaf583b7d9df81375537350c3764c8f8f02",
      "tasks/git_metrics_approval.json": "3e450bc291d7f1f580970660bbc2544923c911fa896696048f762da58282dbce"
    }
  }
}
```

## 交接投递状态

已向岗位4协调会话 jx70t04 发送共享文档位置、字段口径、两条运行样例和版本状态。Codecast确认消息已排队；目标机器当前无在线daemon，待其恢复后自动投递，暂未收到岗位4收悉确认。共享文档已创建，可跨机器读取。
