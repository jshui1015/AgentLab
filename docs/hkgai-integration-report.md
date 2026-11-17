# HKGAI真实集成验证报告

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

验证配置：教师网关 `https://api1.hkgai.net/v1/chat/completions`，模型 `t2_hkgai-v3_fp8_1m_e7`，使用本地.env。共37次真实HTTP请求，两批运行约32.88秒。API费用和token用量未统计。

## 结果

| 场景 | 结果 | 实际证据 |
| --- | --- | --- |
| 任务分解 | 通过 | 模型生成4节点依赖图（3个Coder、1个Verifier）；真实Docker执行词频脚本，文件通过硬规则和模型验收 |
| 拒绝 | 通过 | 实际模型返回reject_task；父任务没有执行，下游取消，独立分支完成 |
| 求助 | 通过 | 模型返回request_help，Researcher实际调用HKGAI生成建议，Coder随后accept_task并执行 |
| 主动委派 | 通过 | 模型返回delegate_task；运行时授权创建Researcher子任务；子任务执行并回传结果，父任务恢复执行 |
| 预算耗尽 | 通过 | 真实模型先发送消息，单轮协商预算耗尽，处理器未执行 |
| 失败传播 | 通过 | 真实模型接受任务，运行时注入父任务失败；下游CANCELLED，独立分析任务SUCCEEDED |

首批：`runs/hkgai-validation-3c0ca870f74643b38efbea408b09a75f/report.json`，32次请求。前4项通过；全局API预算提前耗尽使最后2项未得到有效覆盖，首批报告保留FAILED记录。

补跑：`runs/hkgai-validation-4d93c88f65f5486398a82f65e1f101d7/report.json`，5次请求，仅补跑后2项，两项均通过。六类覆盖由两批证据组成，并非宣称单次六项全通过。

每份report.json保存脱敏请求消息、模型响应、耗时、调度状态和场景断言。runs被Git忽略，提交实验材料时应选择性整理，不上传.env。summary.md为对应批次简表。

## 范围和发现

本次为定向接口集成验证：为了确定性覆盖各分支，在协商system提示中指定测试场景及动作选择，所有响应仍来自真实HKGAI，没有替换返回值。失败传播通过显式处理器故障注入触发。由此可证明真实响应能够经过解析、权限、预算和调度，不证明模型会在未知任务中自主选择最佳动作，也不是课程正式测试集成绩。

任务分解场景使用真实Docker和文件；其余场景主要验证消息和状态，执行处理器使用真实模型文本分析（失败节点除外），不代表所有工具已完成。

该历史批次的 Coder 处理器要求每个Coder子任务完成完整原任务，模型拆出3个Coder节点时会重复完整产出，增加请求开销。后续版本已引入子任务专用输入、输出和验收，见 [新版最小堆验证记录](agent-verification.md)。原始批次结果按测试当时的版本保留。

## 重跑命令

```powershell
python -m src.cli.verify_hkgai --max-requests 48
python -m src.cli.verify_hkgai --cases budget failure --max-requests 8
```

该入口是显式联网测试，不属于默认unittest；每次重跑消耗额度，新建独立报告目录，不覆盖旧报告。默认最多48次请求，单次请求30秒超时。
