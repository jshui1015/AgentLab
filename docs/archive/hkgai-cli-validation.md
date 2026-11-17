# 统一 CLI 真实 HKGAI 验证记录

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

本次使用本地 `.env`、教师网关和 `t2_hkgai-v3_fp8_1m_e7`，通过 `python -m src.cli.app run` 发起真实模型调用，并在 Docker 中实际执行生成的 Python。没有用 Mock 替换模型响应。

## 运行结果

| 任务 | 运行 ID | 结果 | 单次进程耗时 | 说明 |
| --- | --- | --- | --- | --- |
| 最小堆 | `df0dac649ddb43a8abf825440aebe7c2` | FAILED | 91.009 秒 | 实现通过局部独立验收；测试生成响应截断，文档生成连接失败或超时 |
| 最小堆 | `284878c8df1c4f1bafb6be1c3a3a90e5` | FAILED | 6.777 秒 | 规划遗漏最终 Verifier 的依赖，运行时校验拒绝执行 |
| 最小堆 | `31cda5eea20946a1b584ad1814e2fea5` | FAILED | 104.413 秒 | Researcher 将需求分析误判为交付物验收，返回失败，最终节点取消 |
| 词频统计 | `59aeb7fe1a214f38a05c3cab9565a243` | SUCCEEDED | 132.669 秒 | 3 个节点全部成功，累计执行 3 次，返工 0 次 |

每次运行使用不同代码阶段：首次发现问题后提高响应预算与超时，随后明确最终验收依赖，再修正 Researcher 提示。这些是开发联调记录，不能作为固定配置下的正式成功率统计。前三次失败记录保留在各自运行目录。

## 已验证的成功链路

词频任务的模型计划包含 `coder_script`、`coder_run` 和 `verifier`：

1. 第一 Coder 读取输入，生成 `word_freq.py`，真实执行 Python，并通过局部独立验收。
2. 第二 Coder 获取声明的依赖产物，真实执行脚本，生成 `result.md`，通过局部验收。
3. 最终 Verifier 审查声明输入和报告后通过，运行时发布总任务交付物。
4. 统一 CLI 的 `status` 与 `metrics` 读取同一运行记录，显示 3/3 成功、完成率 100%、返工 0 次，跨恢复耗时为 N/A。

发布的报告内容为：

```markdown
# 词频统计

- agent: 2
- team: 1
```

最终交付物为 `runs/59aeb7fe1a214f38a05c3cab9565a243/result.md`；代码和各节点执行/验收证据保存在该目录的 `graph.json` 中，SQLite 检查点也保留在同一目录。`runs/` 不纳入 Git。

## 本次调整

- HKGAI 客户端默认响应预算从 2048 提至 8192 tokens，单次请求超时从 60 延长至 90 秒；仍拒绝截断响应，不自动重试网络错误。
- 规划提示要求最终 Verifier 显式依赖全部其他节点，防止遗漏独立分支。
- Researcher 提示明确要求直接完成分析，避免将尚未执行的 Coder 当作验收对象。
- `.env.example` 更新为教师 HKGAI 配置，不包含密钥。

新增响应预算和截断处理测试，全量 150 项回归测试通过；提示修订后另行通过 11 项应用运行测试。

## 复现

```bash
python -m src.cli.app run --task tasks/word_count.json --max-revisions 1
python -m src.cli.app status --run-id 59aeb7fe1a214f38a05c3cab9565a243
python -m src.cli.app metrics --run-id 59aeb7fe1a214f38a05c3cab9565a243
```

新运行会调用真实模型、消耗额度并生成新的运行 ID；模型结果存在变化，不保证复现相同计划。Token 用量和费用未采集。本次不验证审批主流程、GitHub 远程推送、记忆、恢复中的动作重放或正式课程测试成绩；最小堆任务此次未整体通过。
