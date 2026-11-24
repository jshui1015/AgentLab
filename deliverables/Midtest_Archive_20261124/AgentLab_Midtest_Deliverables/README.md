# AgentLab Midtest 产物归档

本包对应演示文稿 Midtest 结果中的六次选定成功历史运行，共 20 个已发布文件。原文件内容保持不变。每个文件已按参考证据核对大小和 SHA-256。

这不是当前版本重跑，也不是全部尝试的成功率。归档不含对话、模型消息、审批记录或可恢复检查点。新闻与投资内容保留历史输出，不代表重新核实其事实或时效性。

## 目录

| 任务 | 目录 | 状态 / 节点 | 总耗时 | 返工 |
|---|---|---|---:|---:|
| 会议室预约系统 | [01_Software_Booking](01_Software_Booking/) | SUCCEEDED / 4/4 | 86.04 s | 0 |
| 预约使用仪表盘 | [02_Software_Dashboard](02_Software_Dashboard/) | SUCCEEDED / 3/3 | 105.10 s | 0 |
| 校园 AI 新闻与多渠道稿件 | [03_Newsroom_Campus_AI](03_Newsroom_Campus_AI/) | SUCCEEDED / 5/5 | 75.99 s | 0 |
| AI 写作检测器事实核查 | [04_Newsroom_Fact_Check](04_Newsroom_Fact_Check/) | SUCCEEDED / 3/3 | 67.26 s | 0 |
| 模拟投资方案 | [05_Fund_Investment_Proposal](05_Fund_Investment_Proposal/) | SUCCEEDED / 3/3 | 68.61 s | 1 |
| 半导体行业 HTML 演示 | [06_Fund_Semiconductor_Deck](06_Fund_Semiconductor_Deck/) | SUCCEEDED / 4/4 | 218.84 s | 0 |

## 如何查看

- **会议室系统和仪表盘**：分别阅读任务目录内的 README.md。它们是 Flask 项目，需按说明启动服务后访问；templates/*.html 是模板，直接双击会出现未渲染的模板语法。两个任务的 app.py 不要混放。
- **新闻稿与投资方案**：直接打开对应 .md / .txt 文件。
- **半导体演示**：打开 06_Fund_Semiconductor_Deck/semiconductor_deck.html；来源和说明见同目录 sources.md、deck_summary.md。

## 来源与校验

- evidence/midterm-reference-runs.json：原始参考证据，含运行 ID、计时、节点及已发布文件摘要。
- evidence/midterm-test-results.md：原报告副本；其中仓库相对链接在本包中可能无法打开。
- FILE_MANIFEST.json：归档路径、原发布路径、来源运行与 SHA-256。

总耗时使用历史 Graph 指标，包含 Graph 内记录的人工等待，不包含启动前的澄清。这里只校验归档完整性，没有重新执行代码、启动服务或验收页面。
