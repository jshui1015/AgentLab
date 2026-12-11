# 自然语言交互改造

当前分支：`conversation-interaction`。

已接入共享对话状态、统一语义路由、讨论方案与确认执行、运行中查询进度、变更队列、安全暂停与恢复，以及默认聊天的已验证快照续作。对话状态位于 `runs/conversation-state.sqlite`，与 Graph 检查点和 Agent 经验记忆分开。需求和授权决策保留用户原文及消息来源，模型不能借此提升工具权限。

**实现边界：**运行中的变更先保存；当前版本验收通过后，系统从已验证快照创建续作并重新验收。当前没有直接改写执行中的 DAG，也没有实现任意需求变更下的原地节点选择性失效。这与最初方案中的即时重规划有区别，不能宣称六项方案逐条全部完成。

暂停在节点或工具动作边界生效，不能中断已经发出的模型调用。恢复不绕过审批和澄清。普通问答不应覆盖开发目标，应用启停与任务暂停分开。

回归结果、真实测试中的失败与重跑记录及指标口径见 [完整实现与验证说明](../docs-en/conversation-interaction.md)。真实 API 的软件、文档、数据分析示例已有完成记录；旧失败未删除。浏览器多轮记录见 `docs/evidence/conversation-browser-20261208.json`，包含失败、恢复成功及额度中断，不能按全部首轮通过统计。对话准确率及稳定提速尚无足够的固定外部评分实验，不能由成功案例推出。


Latest validation: `conversation-labeled-routing-20261208.json` contains 8 fixed, externally labeled real-model routing cases (8 passed, 0 wrong targets and 0 unnecessary clarifications in this small set). `conversation-verdict-retest-20261208.json` records the successful fresh task after the verifier metadata fix. The browser first exposed the extra `files` verdict field in failed run `f4ee13264a3f47b38b54cdb6dec2e07a`; that record remains unchanged.

## 本轮浏览器复测补充

- 修复终态任务误排队：路由调用结束后重新查询真实状态，已验收任务上的修改转为续作。
- 修复失败重试丢需求：保留原始排队修改和失败结果，通过正常重试追加结果记录；成功后不再重复应用。
- 修复失败回复误称完成：未通过验收时明确说明旧交付保留。
- 新任务归档旧需求来源，同时清理旧方案和讨论，避免串入无关要求。
- 本地回归：245 项，238 通过、7 跳过；具体命令和环境见证据 JSON。
- 浏览器恢复运行 `c8ddfbf0e22d4b2ea41ab8a537528719` 成功；外部核对原有七个章节保留、新增排障清单，去除 Markdown 标记后 286 词。
- 追加运行 `2259b06e7e34498d807fb824dfd450dc` 遇到 DeepSeek HTTP 402（余额不足），尚未验收，不计成功。已停止继续付费调用。

本轮没有手改生成代码或运行状态。任意运行中 DAG 改写、选择性原地失效和并发冲突自动合并仍不是当前实现能力；不能宣称六项原方案逐条全部完成。

## 充值后的真实复测

2026-12-08：在原浏览器聊天中只发送“Please retry the last update now.”，成功启动续作 `d32b860fce55481eab85bae3468dec67`，父版本为已验收的 `c8ddfbf0e22d4b2ea41ab8a537528719`。实现与独立验收均通过，浏览器显示成功及完整预览。外部核对全部旧章节保留，新增 Post-Event Follow-Up Checklist，去除 Markdown 列表及标题标记后共 336 词，少于原 400 词限制。原额度中断运行保留。

另外完整执行了“讨论 → 补充要求但暂不执行 → 确认执行”的真实数据分析案例，运行 `b21fb298b99949b6a5dcf110a26b7421` 成功；检查实际报告中的区域合计 300/350、月份合计 320/330、总计 650、环比 3.13% 均正确。详见 `docs/evidence/conversation-after-recharge-20261208.json`。这两次复测没有手改交付文件或运行状态；它们不代表原六项方案的所有边界均已实现。

## 2026-12-08 对话契约整改进度

补充需求操作账本、混合意图校验和统一结果展示。80 项回归中 79 项通过、1 项跳过。软件、文档、分析任务完成真实 API 执行；浏览器网页任务 d004d7fd880b4ca1af3cc8b3c9bbca13 未通过最终证据校验，因此部署及续作验收尚未完成。完整状态见 evidence/conversation-contract-progress-20261208.json，本轮不能标记全部完成。

后续修复：浏览器复测证据可关闭匹配的导航缺陷；静态 index 与首页仅在响应内容一致时视为同页；功能显示名称与页面标题分离，仍要求声明的关键内容可见；刷新复用统一交付展示，避免重复文件清单。真实首轮网页运行 0734d6b8409843c1aee08d962d1708cc 已成功部署。续作暴露的标题匹配问题已改，但最终浏览器重测被自动审批服务额度限制阻断，仍未完成完整验收。最新回归结果以 evidence/conversation-contract-regression-latest-20261208.json 为准。


最新端到端验收：真实 DeepSeek 经 Gradio 新聊天完成网页创建 → 进度询问 → 同聊天续作 → 自动升级部署。运行 8741bf9f824e4674b03a0d61b6279783 与 f93fbf96d466491986cf53f1a6a54abb 均成功；直接浏览器确认新增说明可见，产物对比确认原标题和议程不变。重启 UI 后恢复聊天，确认详情折叠、无重复文件卡片、英文正文无内部中文原文。新版运行，旧版升级后停止。证据：evidence/conversation-browser-final-20261208.json。最新相关回归 68 通过、1 跳过。本次为单组真实配对验收，不代表任意任务稳定性已证明。
