# 岗位 3 验证与回归修复报告

日期：2026-11-18。当前功能分支 `codex/role3-memory-v1` 的 **497 项全量测试全部通过：0 failure、0 error、0 skip**，约 31.881 秒。运行使用默认 macOS 临时目录，没有设置 TMPDIR 绕过。最新 [数据集验收](evidence/role3-memory-benchmark-validation.json)、[原始日志](evidence/role3-memory-benchmark-tests.log)；此前 485 项主流程验收 [JSON](evidence/role3-memory-runtime.json) 与 [日志](evidence/role3-memory-runtime-tests.log) 保持不变。本轮不合并 main。

## 可量化对照数据

新增 [memory-ab-v1](../benchmarks/memory_ab/v1/README.md)：24 个测试样例、8 个独立训练样例、8 条人工整理的训练经验，覆盖词频、否定情感规则、去重和检索；包含 4 个简单对照项与 20 个边界项。提供确定性答案键、严格 JSON 评分器、配对批跑脚本、CSV 和分组统计。答案键只由宿主评分器读取；Agent 工作区只获得当前输入与同一规则。

新增 12 项测试验证手算参考答案、数据版本哈希、训练／测试隔离、评分拒绝布尔冒充整数／重复键等问题、预算与配对、默认不调用 API、待审批单列、负增益和模型错误放行，以及完整 Graph 的独立副本对照。参考算法模拟响应下两组同样正确，未人为制造收益。此轮验证没有调用真实模型；新增数据的真实得分留待明确预算后运行。

## 主流程、网页与测试配置

已接通任务 memory_mode、默认 SQLite provider、实际 Agent 身份、规划／执行／验收上下文、终态经验、独立验收反馈与检查点恢复。新增 12 项运行时／网页业务测试覆盖 on/off、同角色身份隔离、终态恢复去重、人工暂停恢复、数据库固定、后端错误可见、词频匹配、可选需求台账修复、并发事件序号、隔离对照及无 API 的保存结果回放。另有 3 项测试配置与请求预算测试，确认普通运行不会读取 NLP_TEST_* 密钥。

Gradio Memory Lab 的离线新记忆输入和真实结果回放均已在浏览器操作验证。DeepSeek 最新真实对照两组均成功，on 命中 1 条并写回 4 条，off 无读写，16 次模型请求。此前三轮失败记录全部保留；这一小型样例不证明普遍质量提升，细节、预算、失败原因和操作见 [网页验证说明](role3-memory-lab.md)。

## 本轮修复

1. **路径兼容性。** 对执行快照、Verifier 工作区和历史交付文件的项目根目录统一调用 `resolve()` 后再比较，避免把 macOS 的 `/var/...` 与 `/private/var/...` 当作不同位置。保留入口、产物及授权范围检查。
2. **CLI 断言。** 将过时的中文文案断言同步为当前英文界面，继续检查状态、数字、消息投递、审批范围及只读行为。
3. **需求追踪模拟计划。** 为原先四条联调用例的模拟计划补充有效 `requirement_ledger`，引用真实用户请求并映射到验收条件，避免重规划时耗尽模拟回复。保留生产代码的需求追踪校验。
4. **测试接口。** 审批模拟函数接收 `review_findings`；聊天输入测试区分结构化观察消息与普通工具使用提示，继续核对输入内容、只读限制及私有内容不可见。
5. **资源清理。** 显式关闭两处测试 SQLite 连接，避免延迟资源警告影响其他测试的 CLI 错误输出断言。

新增三条路径别名回归：

- 快照临时根目录通过符号链接访问时，合法入口和数据输出有效，越界入口及输出仍被拒绝。
- 项目根目录通过符号链接访问时，可以授权并冻结上一轮已验收产物。
- Verifier 使用符号链接工作区时，可以执行自己的独立测试，原交付代码保持不变。

这些回归在本机全部实际运行，没有跳过。

## 全量结果与历史对照

| 版本／运行 | 测试数 | failure 记录 | error 记录 | 结论 |
| --- | ---: | ---: | ---: | --- |
| 未修改上游 ad83761 | 446 | 51 | 6 | 历史基线失败 |
| 记忆后端首版 1aa16a2 | 467 | 51 | 6 | 历史失败签名与基线一致 |
| 回归修复 47da1e5 | 470 | 0 | 0 | 全部通过 |
| 主流程与 Memory Lab | 485 | 0 | 0 | 全部通过 |
| memory-ab-v1 数据与批跑器 | 497 | 0 | 0 | 全部通过 |

历史失败包含一个父用例中的多条子测试记录，不能简单相减计算通过用例数。原始 [role3-regression-comparison.json](evidence/role3-regression-comparison.json) 保持不变，以保留初版结果。当前结果记录 Python、平台、耗时、测试源码 SHA-256 及日志摘要 SHA-256，避免将历史记录冒充本次验收。

当前环境为 macOS arm64、Python 3.13.9、Docker 29.7.2、`python:3.13-slim`。旧 470 项修复的 [JSON](evidence/role3-regression-fixed.json) 保持不变，补充其 [原始日志](evidence/role3-regression-fixed.log) 便于复核。没有过滤失败项或跳过测试。

## 已覆盖的关键验证

- 21 项记忆测试：真实子进程重启、同角色不同身份隔离、重放与冲突、返工轮次、失败反馈、中文检索、并发首次写入、provider 加载和适配器恢复。
- 审批、拒绝、批准后目标／轮次变更、一次性权限、执行快照、跨进程恢复及越权拒绝等现有回归。
- 3 条真实 Docker 烟雾测试；其模型响应由脚本模拟，不消耗真实模型 API。
- 新增路径别名回归及旧测试恢复后此前被遮住的完整断言。
- 原有合成记忆演示 8 项检查已通过，证据见 [role3-memory-backend.json](evidence/role3-memory-backend.json)。

## 复现

```bash
python3.13 -m unittest discover -s tests -p test_memory.py -v
python3.13 scripts/role3_memory_demo.py

# 启动 Docker Desktop 并准备 python:3.13-slim 镜像后，使用默认环境执行：
python3.13 -m unittest discover -s tests -v
```

核心测试未增加 Python 包；网页使用独立 `.venv` 安装 `requirements-ui.txt`，本机 Gradio 6.32.0。测试期间不设置 TMPDIR 来规避路径检查，不关闭审批、需求追踪或只读策略。

## 后续验收边界

全量确定性回归使用模拟模型响应；真实 DeepSeek 小型对照另行报告，不混入单元测试通过数。Graph 与原 Gradio 已接通记忆生命周期，经验摘要仍为保守模板及实际验收反馈。正式课程 HKGAI／Mid_Test、多任务重复实验、跨平台复跑和岗位 4 独立复核仍待进行。当前均在功能分支，尚未合并 main。
