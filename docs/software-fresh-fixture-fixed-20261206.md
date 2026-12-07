# 修复版本全新软件组测试（2026-12-06）

结果：Task1 FAILED，按约定停止；Task2 未提交。模型为真实 DeepSeek Flash，Docker 与 Chromium 镜像预检通过。原始 Mid_Test 题面、新群聊、一次必要澄清，正常记忆默认值；未手动修改代码、测试预期或追加修复引导，源码哈希未变化。没有发生人工审批。

Task1 运行 ID：`95098860eceb4ecea00e01951daa5644`。

| 任务 | 状态 | 活跃耗时 | 返工 | 子任务完成率 |
|---|---|---:|---:|---:|
| Task1 预约系统 | FAILED | 155.76 s | 1 | 4/5 |
| Task2 仪表盘 | NOT_RUN | — | — | — |

## 失败原因

首轮 QA 报告交付 test_app.py 的 pytest 测试在同进程运行后污染数据库，导致随后预约返回 409，以及交付测试先失败后成功的非隔离问题。系统据此对测试节点返工。

最终 QA 的 12 项独立业务测试全部通过，但没有重新执行交付 test_app.py 来验证数据库污染及稳定性缺陷是否修复，因此缺陷台账保持 UNVERIFIED，任务终态正确地未放行。最终错误为：

```text
Previously reported defects lack matching runtime tests or independent document re-review evidence.
```

这不是已确认的业务代码仍然错误，也不能据此说之前修复的 setUpModule 问题复发；它暴露的是 QA 返工后遗漏针对原缺陷的复测，缺少交付套件和隔离行为的独立证据。

下一步需让最终 QA 显式接收未关闭缺陷清单，实际复跑修正后的交付套件，并核对执行前后数据库隔离、记录对应证据；不能仅凭另一组业务测试通过就关闭缺陷，也不能删除台账来绕过失败。

本轮失败记录保留，没有开始 Task2、没有手工修复后重记成功。证据位于 `docs/evidence/software-fresh-fixture-fixed-20261206/`，包括冻结、预检、原始对话及指标、最终 QA、缺陷台账与摘要。
