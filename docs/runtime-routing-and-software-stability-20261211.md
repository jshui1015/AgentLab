# 对话路由修复与软件组续作稳定性提升（2026-12-11）

本报告记录 2026-12-10 至 2026-12-11 期间针对真实 DeepSeek 复测暴露的路由、记忆、规划、缺陷台账与浏览器验收问题所做的修复及实测验证。

## 1. 修复内容

### 1.1 对话路由与群聊恢复
- **澄清回答矛盾路由纠正**（`src/application/conversation_service.py`）：当存在待澄清请求且模型返回 `answers_pending=true` 与 `kind='answer'` 的矛盾组合（且授权为 `not_requested`/`allowed`，非 `deferred`）时，自动纠正为 `kind='new'`、`execution_authorization='allowed'`，避免用户回答澄清问题后被当成普通问答而跳过任务图。
- **路由异常不再误报应用控制意图**（`src/application/group_tasks.py`、`src/application/assistant.py`、`src/ui/gradio_app.py`）：网络超时或提供商异常时不再包装为 `APP_CONTROL`（“无法判断应用控制意图”）。群聊返回 `status='ROUTE_UNAVAILABLE'` 并携带真实错误且不写对话记录以便直接重试；Gradio 收到该状态时抛出 `gr.Error` 明确提示；单聊直接返回真实错误信息。
- **群聊失败重试目标运行修正**（`src/application/group_tasks.py`）：在群聊中重试失败的续作任务（如 Task 2 失败而 Task 1 已成功）时，优先将 `route.get('target_run')` 传给 `immediate_reply`，并回传恢复尝试的新 `run_id` 与 `status`，不再误用更早成功的 `current_app` 导致“任务已完成”误判。

### 1.2 软件组续作稳定性
- **记忆检索分层降权与防污染**（`src/memory/store.py`、`src/orchestration/graph_memory.py`）：`retrieve_memory` 按 `SUCCEEDED+final > SUCCEEDED > FAILED/CANCELLED > INVALIDATED` 分层排序，并在 `memory_scope` 中明确禁止照搬 `[INVALIDATED]`/`[FAILED]` 记忆中的指标口径或示例，消除历史失效记录对后续任务的污染。
- **实现与开发自测同节点 + 续作 Schema/写路径检查**（`src/application/runs.py`）：
  - 规划提示要求 Python 应用/库（含续作扩展）将单一整合单元测试文件（如 `test_app.py`）与实现放在同一 `dev` 节点，让 `dev` 在同一 attempt 内用 `run_python` 自测并即时修错，减少跨节点返工；
  - 续作涉及历史事件或状态变迁统计（如取消率）时，要求规划器检查 `previous/` 存储 schema 与写路径，把表结构迁移与保留状态记录的写路径改造（如软删除 `status` 列）显式写入实现节点验收条件；
  - `coder` 返工证据增加 `code_revision_guidance`，要求修改实际可执行代码逻辑而非仅改写 docstring。
- **文档与上游源码不一致缺陷的台账关闭**（`src/orchestration/defect_ledger.py`）：当 `independent_document_review` 报告的缺陷同时涉及文档输出与上游代码输入，且上游源码修复后再次独立文档复审通过时，正确标记为 `RESOLVED`（仍保留纯代码缺陷和命名测试必须具备运行时测试证据的约束）。
- **浏览器验收极值防平局约束**（`src/evaluation/browser_contract.py`）：对唯一极值标签（如最忙日/时段、最常用/最少用房间）做 `assert_text` 前，要求夹具保证各候选计数严格区分无平局，避免在多个并列项中硬断言任意一个名称。

## 2. 自动化单元测试
- `tests/test_route_contradiction.py`（新增）与 `tests/test_route_unavailable.py`（新增行为测试）覆盖矛盾路由纠正、真实错误暴露及群聊失败重试目标选择。
- `tests/test_document_repair.py` 新增上游源码修复关闭文档不一致缺陷的回归测试。
- 针对性回归结果：
  - `test_memory` + `test_memory_benchmark` + `test_memory_runtime`：46/46 通过；
  - `test_application_runs` + `test_document_repair` + `test_route_unavailable` + `test_route_contradiction`：33/33 通过；
  - `test_document_repair` + `test_defect_retests` + `test_browser_defect_retest` + `test_runtime_reliability`：30/30 通过；
  - `test_*browser*.py`：31 通过、8 跳过、0 失败。

## 3. 真实 DeepSeek 端到端验证（三场景 6/6 全部通过）

| 场景与题目 | 运行 ID | 状态 | 成功节点/总节点 | 返工 | 活跃耗时 | 证据文件 |
|---|---|---|---:|---:|---:|---|
| 基金 Task 1：模拟投资方案 | `deba0ccbd3b9438d89143316268e86dc` | **SUCCEEDED** | 3 / 3 | 0 | 65.42 秒 | `docs/evidence/fund-rerun-20261211-net.json` |
| 基金 Task 2：半导体 HTML 幻灯片 | `52d22d85ad2842ae83a2a1b40cfee5fc` | **SUCCEEDED** | 4 / 4 | 1 | 211.48 秒 | `docs/evidence/fund-rerun-20261211-net.json` |
| 软件 Task 1：会议室预约系统 | `acdcd6befc22409d809e7a0f25a7767e` | **SUCCEEDED** | 3 / 3 | 0 | 147.42 秒 | `docs/evidence/software-rerun-20261211-v6.json` |
| 软件 Task 2：会议室使用量仪表盘 | `25cebbec21a84985a81ea92385e718f1` | **SUCCEEDED** | 3 / 3 | 1 | 281.57 秒 | `docs/evidence/software-rerun-20261211-v6.json` |
| 新闻 Task 1：校园 AI 报道 | `4fdc29d03be441ccb6581f66f4251e81` | **SUCCEEDED** | 5 / 5 | 0 | 68.62 秒 | `docs/evidence/newsroom-rerun-20261211-net.json` |
| 新闻 Task 2：AI 写作检测事实核查 | `6bc8920467c5437d8597d52812bedddd` | **SUCCEEDED** | 3 / 3 | 0 | 82.44 秒 | `docs/evidence/newsroom-rerun-20261211-net.json` |

### 独立检查与边界说明
- **基金 Task 2 幻灯片浏览器检查**：通过 Playwright 驱动本机 Edge（1280×720）验证了 15 页幻灯片的方向键、`Space`/`PageDown`/`PageUp` 翻页与首尾不回绕行为，页码 `1 / 15` 至 `15 / 15` 正确，0 JS 报错、0 溢出（屏幕 Previous/Next 按钮仅确认存在，未点击；内容事实未额外人工逐条核验；澄清回答为代选）。
- **软件组本地部署与平滑升级**：Task 1（`acdcd6befc22409d809e7a0f25a7767e`）与 Task 2（`25cebbec21a84985a81ea92385e718f1`）均自动完成 Docker 本地部署与浏览器入口验收；Task 2 激活后完成数据卷迁移升级并运行于本地容器，旧容器自动停止。
- **新闻组产出**：Task 1 产出 `news_report.md`、`channel_pack.txt`、`sources.md`（5/5 节点、0 返工）；Task 2 产出 `ai_detector_factcheck.md`、`sources.md`（3/3 节点、0 返工）。内容事实由独立 fact-check 节点核验，未额外人工逐条背调。
