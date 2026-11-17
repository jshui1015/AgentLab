# SQLite检查点与恢复（安全边界版）

> 文档核对：2026-11-18。推荐统一 run/resume 命令；旧 src.cli.graph 仍兼容。检查点还保存规划模式、团队、提供商、continuations、run_events 和 timing。禁止跨提供商静默恢复。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

新任务：`python -m src.cli.graph --task tasks/word_count.json`

恢复：`python -m src.cli.graph --resume <输出的32位运行ID>`

运行目录新增checkpoint.sqlite，使用SQLite事务原子保存任务图（含动态子任务）、状态、结果、依赖、父子关系、返工预算/历史、会话消息、协商事件、已消费轮次和决策。持久化数据仅为JSON，不保存API密钥；恢复重新读取.env。完成的节点跳过，已有计划不会重新调用Supervisor生成。input文件不重新复制。使用Windows文件锁阻止同任务并发恢复。

已保存的普通消息不会再次发送，协商从下一轮继续，accept/reject决策可以复用。返工完整应用后与任务结果一起保存；运行时的中间结果不作为新检查点。恢复必须使用同一代码版本、工作目录与配置，禁止手改数据库。

安全限制：检查点phase=safe时可继续；若退出发生在处理器（包含整个Coder工具循环）、帮助请求或嵌套委派处理中，phase标记现场，--resume明确报需要核查，绝不自动重放。当前不支持恢复到单个Python动作，不提供人工确认后的强制重跑参数。工具执行前标记和执行后结果提交之间仍存在不确定窗口，无法保证任意外部动作恰好执行一次。

模型协商请求尚未收到并保存响应时，恢复可能重新请求，产生重复API费用。Supervisor首次规划尚未保存前退出，尚无可恢复计划。Ctrl+C或强制关闭后保留最后完整检查点；中断期间不会覆盖为成功。

失败/成功任务终态可重新导出报告但不会自动重试已完成失败节点。`graph.json` 的 `elapsed` 表示单次进程时间；跨恢复墙钟、活跃执行和人工等待以检查点 `timing` 及 metrics 接口为准。数据库是运行时审计信息，可能含任务内容及私聊，不应广播给Agent或提交Git。

## 审批等待补充

Graph 现支持将明确的审批等待保存为安全检查点，包含原动作、request_id、上下文、轮次、对话和持久工作区。恢复保持原 attempt，批准才执行，拒绝返回 Agent，UNKNOWN 停止核查。实际 handler 中断仍不自动重放。详细流程与真实证据见 [Graph HITL](graph-hitl.md)。
