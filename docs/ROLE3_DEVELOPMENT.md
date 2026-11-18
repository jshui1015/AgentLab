# 岗位 3 开发与集成记录

本文记录岗位 3 从独立开发到合入 AgentLab 的过程。

- 已核实来源：`https://github.com/jshui1015/AgentLab`。
- 起始版本：`ad83761`（2026-11-18 的上游 main）。
- 开发分支：`codex/role3-memory-v1`。
- 保留上游提交历史；按用户最新指示将功能分支推送到上述仓库，后续在该分支持续修改和测试。
- 初期按用户要求只在功能分支验证；2026-11-18 用户随后明确授权“合并到main”。本次在完整回归通过后快进合入 main，保留功能分支继续开发。合并前证据见 [role3-main-integration.json](evidence/role3-main-integration.json)。

## 阶段 1：记忆后端

已实现按 Agent 身份保存和检索经验，包含跨进程持久化、失败经验、反馈、适用条件、冲突检测、恢复时去重，以及并发写入。

```bash
python3.13 -m unittest discover -s tests -p test_memory.py -v
python3.13 scripts/role3_memory_demo.py
```

演示全部在临时目录中进行，不调用真实模型，不需要 API 密钥，不修改课程测试数据。

详细接口、配置、数据边界和清理方式见 [记忆后端说明](role3-memory.md)。固定的合成演示证据见 [role3-memory-backend.json](evidence/role3-memory-backend.json)。

合并前 **497 项全量测试全部通过，0 失败、0 错误、0 跳过**，包含 21 项记忆后端、12 项主流程／网页业务、3 项测试配置与预算、12 项量化数据与批跑器回归，以及 3 项真实 Docker 烟雾。测试使用默认 macOS 临时目录。历史验收证据保持不变，最新结果见[验证报告](role3-validation.md)。

## 阶段 2：Graph 主流程与网页接入

已将 `memory_mode` 传入运行对象，默认加载 `src.memory`；规划、执行和验收前注入对应 Agent 私有经验，终态后记录经验，记忆状态与检查点一同持久化。真实身份与执行角色分开，恢复固定原数据库和去重键；等待人工时不写终态经验，off 跳过读写。

原 Gradio 新增 Memory Lab：可以输入示例记忆、运行隔离的 on/off 对照、查看检索／注入／执行／写回事件和已有运行。保存的对照可直接回放，不再调用模型。操作和测试边界见[网页说明](role3-memory-lab.md)。

## 阶段 3：真实模型与正式评测

已使用用户授权的 `nlp_test` DeepSeek 配置运行小型真实对照，保留规划失败及预算失败记录。密钥和 tracking ID 仅在本地忽略的 `.env`，普通聊天不读取该配置，每组限制 12 次请求及每次 2048 输出 token。最新脱敏结果见[真实对照](evidence/role3-memory-real-comparison.json)。

后续已用 DeepSeek 完成 Mid_Test 的有限对照和跨任务闭环。当前测试证据与岗位 4 复核入口见[测试总报告](test-results-summary.md)。固定 HKGAI 配置的正式多任务对照仍待验证。

已提供 [memory-ab-v1](../benchmarks/memory_ab/v1/README.md) 量化诊断集（24 测试、8 训练、8 条人工整理经验），独立答案键、评分器和 on/off 配对批跑脚本。数据初次交付的 497 项回归不调用真实 API；不能把参考算法的离线测试当作记忆增益。

后续按用户要求完成冻结版本的真实 DeepSeek 首轮：24 对／48 运行，450 HTTP；正式交付完全正确 off9/24、on11/24，配对 on赢2／off赢0／平22。其中一道新增成功题的关闭组已有正确草稿，差值包含交付流程影响，不能作记忆的因果提升结论。完整 [结果、图表与原始数据](evidence/memory-ab-real-20261118/README.md) 已另行归档，未执行三次重复或正式HKGAI批测。

每个阶段记录自己的测试证据；合成演示、历史参考运行和当前真实模型实验分别报告。
