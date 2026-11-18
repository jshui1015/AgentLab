# 岗位 3 独立开发仓库

本仓库用于 2026-11-18 开始的岗位 3 开发和本地测试。

- 已核实来源：`https://github.com/jshui1015/AgentLab`。
- 起始版本：`ad83761`（2026-11-18 的上游 main）。
- 开发分支：`codex/role3-memory-v1`。
- 保留上游提交历史；按用户最新指示将功能分支推送到上述仓库，后续在该分支持续修改和测试。
- 用户要求先验证效果，再决定合并；不得直接推送或合并到 `main`。本阶段不创建 PR。

## 阶段 1：记忆后端

已实现按 Agent 身份保存和检索经验，包含跨进程持久化、失败经验、反馈、适用条件、冲突检测、恢复时去重，以及并发写入。

```bash
python3.13 -m unittest discover -s tests -p test_memory.py -v
python3.13 scripts/role3_memory_demo.py
```

演示全部在临时目录中进行，不调用真实模型，不需要 API 密钥，不修改课程测试数据。

详细接口、配置、数据边界和清理方式见 [记忆后端说明](docs/role3-memory.md)。固定的合成演示证据见 [role3-memory-backend.json](docs/evidence/role3-memory-backend.json)。

当前 **470 项全量测试全部通过，0 失败、0 错误、0 跳过**，包含 21 项记忆专项、3 项新增路径别名回归和 3 项真实 Docker 烟雾测试。测试使用默认 macOS 临时目录，没有路径绕过设置。初版与上游基线相同的失败已修复，历史记录保留。8 项合成演示检查也已通过。详情见[验证报告](docs/role3-validation.md)。

## 阶段 2：Graph 主流程接入（待做）

将任务配置中的 `memory_mode` 传入运行对象；加载 `src.memory` provider；在规划、执行和验收前注入对应 Agent 经验；在终态后记录经验；将记忆状态与检查点持久化；使用注册表中的真实 Agent ID 和角色。

当前设置 `AGENTLAB_MEMORY_PROVIDER=src.memory` 只能使适配器加载后端，尚不能使 CLI/Gradio 主流程自动使用记忆。阶段 1 的演示与测试不代表完整运行链路已接通。

## 阶段 3：真实模型与对照实验（待做）

使用仓库 `Mid_Test/` 和固定的模型、预算与验收条件，与岗位 4 对接 on/off 实验。保存初始记忆快照和脱敏运行记录。真实模型需要本地配置有效密钥；仓库 `.env.example` 仅提供配置模板。

每个阶段记录自己的测试证据；合成演示、历史参考运行和当前真实模型实验分别报告。
