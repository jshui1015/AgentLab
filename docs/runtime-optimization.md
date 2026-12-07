# 运行优化与验收边界（2026-12-04）

本轮保留现有调度、检查点和工具权限机制，补充以下能力。完整配置和可复跑命令见 [英文说明](../docs-en/runtime-optimization.md)。

## 审批复用

新的只读 Python 测试审批明确说明授权范围：同一任务、同一 Agent 可重新执行完全相同的测试快照。代码、入口、有效工具权限、执行阶段、CLI 约束和不可变镜像/沙箱配置必须一致；首次执行成功后才能复用。目录、子任务和轮次可不同。写交付产物、额外权限请求和历史单次审批不在范围内；always 模式仍强制审批。复用会真实重跑，并在 SQLite、工具事件和 Trace 中记录原审批 ID，不用旧结果冒充新测试。

## 外部验收

增加 `text_cleanup_cli`、`csv_totals_cli` 和 `stats_json_cli` 三种固定合同，覆盖文本清洗、CSV 分类汇总和 JSON 数值统计。统一约定 `app.py --input PATH --output PATH`，禁网 Docker 执行；模型声称通过仍会被独立结果覆盖。测试不仅验证正确实现，还验证“不清理空白”“重复分类覆盖而非求和”“sum/mean 算错”等实现会失败。这些规则需要匹配接口，不能宣称覆盖任意程序。

## 浏览器自动化

新增固定镜像和可回放的声明式步骤，支持表单、日期筛选、预期文本/属性/数量、图表像素变化，并拦截页面异常。最终 Graph 验收可以配置 `browser_checks`，对同一交付快照自动启动测试；没有镜像或应用未启动不能算通过。没有任意 JavaScript 或 shell 执行步骤。实际 Chromium 已验证正确页面通过、图表不更新和 JavaScript 错误被拒绝。具体选择器与正确值仍须形成明确的验收合同，不是对所有网页自动生成可靠答案。

## 模型往返

已明确判定 single_coder 且没有研究/角色/依赖约束的文档任务使用一名 Coder 加独立 Verifier，跳过规划和协商模型调用。批量读最多 8 个输入，每个路径仍走原执行器权限检查，截断内容明确标注。复杂与不确定任务保留原规划路径。

真实 DeepSeek Flash、相同输入和预算、关闭记忆、单工作线程，交叉顺序进行了两对实验：

| 组别 | 优化前 | 优化后 | 模型调用 |
|---|---:|---:|---:|
| 1 | 13.896 秒 | 7.223 秒 | 10 → 5 |
| 2 | 15.724 秒 | 6.599 秒 | 10 → 5 |

四次报告均通过独立算术核对。均值 14.810 → 6.911 秒，本场景下降约 53.3%；样本很小，不代表所有任务稳定提速。脚本 `scripts/paired_document_performance.py` 使用真实配置并消耗 API 配额。

## 续作升级

根据运行时保存的前序运行关联升级，检查原容器归属与实际数据卷。短暂暂停旧实例，把数据复制到候选独立卷，清除旧源码/缓存，用最终交付代码启动新实例。健康检查通过才停旧实例；失败则恢复旧实例和原数据卷。新实例停启保留自己的最新数据，不会重新复制旧数据覆盖它。

这是有短暂维护窗口的本机升级，不是零停机或任意数据库结构迁移。数据目录变化、运行数据与源码路径冲突需要显式迁移。真实 Docker 已验证数据保留、重启及候选失败回退。健康检查不能替代业务/浏览器验收。

## 证据

- `docs/evidence/extended-acceptance-real.json`：CLI 正反例和真实浏览器。
- `docs/evidence/app-upgrade-real.json`：升级、数据保留和回退；临时测试实例已清理。
- `docs/evidence/paired-document-performance-real.json`：四次真实模型运行、报告和时序。
- `docs/evidence/extended-reliability-regression.json`：最终统一回归。

设置 `AGENTLAB_EXTENDED_DOCKER_TESTS=1` 后运行 `python scripts/check_reliability.py --suite all --report docs/evidence/extended-reliability-regression.json`，包含真实浏览器、CLI、升级和审批集成；未设置时明确跳过这些集成，跳过项不算通过。

最终验证：全量 627 项，615 通过、12 项平台跳过，0 失败/错误；最终清理和 Trace 改动后，再跑 11 项针对性回归（包含真实 Docker/Chromium）全部通过，无跳过。外部验收失败阻止 Graph 发布也有独立路由测试。
