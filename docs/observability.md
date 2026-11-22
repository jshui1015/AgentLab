# 执行可观测性

监控独立于现有调度、权限、审批、恢复与返工机制。原 SQLite 检查点和 get_run_metrics 仍是正式统计的唯一来源。

## 使用
Graph 默认在运行目录创建 observability.sqlite。旧运行无法补回模型调用、Token 或原始响应，页面只能补充展示检查点已有事件。

Gradio 右侧 Execution details 默认折叠，展开后每三秒刷新：时间线、Agent、节点、轮次、失败、Token 与 DAG 依赖。收起后停止刷新。当前活动、聊天和审批入口不变。需重启网页服务加载面板。

~~~powershell
python -m src.cli.app trace --run-id <RUN_ID>
python -m src.cli.app trace-export --run-id <RUN_ID>
~~~

## 配置
读取本地 .env 和环境变量，环境变量优先。不改变模型配置。
~~~ini
AGENTLAB_OBSERVABILITY_ENABLED=true
AGENTLAB_TRACE_CONTENT=metadata
AGENTLAB_TRACE_EXPORTER=none
~~~

metadata 只保存输入输出脱敏后的字符数与哈希，不保存正文。redacted 会额外保存最多 16384 字符的脱敏正文；自动脱敏不能识别所有个人信息，开启前应确认允许记录模型上下文。配置中的模型、搜索和 Langfuse 密钥、Bearer 认证、常见凭据字段始终脱敏。私聊没有独立导出入口，metadata 模式不导出模型上下文中的私聊正文。记录不列入用户交付物，runs/ 不提交 Git。

## 可选 Langfuse
本地监控仅用标准库。导出使用原生 OpenTelemetry OTLP/protobuf，保留原始 ID 和时间戳；不需要 LangChain 或更换模型提供商。
~~~powershell
python -m pip install -r requirements-observability.txt
~~~
~~~ini
AGENTLAB_TRACE_EXPORTER=langfuse
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_PUBLIC_KEY=<自己的项目公钥>
LANGFUSE_SECRET_KEY=<自己的项目密钥>
LANGFUSE_PROJECT_ID=<可选：项目ID，用于页面链接>
~~~

使用 HTTPS；HTTP 只允许 localhost/127.0.0.1。本地部署同样配置服务地址与项目密钥。主程序导出，Docker 继续禁网。

每个执行段结束后后台尝试一批最多 100 条记录。失败保留 outbox，通过 trace-export 重试；超过 100 条时重复命令。任务线程不等待监控网络。成功应答后才标记已发送。服务端接收后本地确认前崩溃仍可能重发，使用相同 ID；这是至少一次交付，不宣称跨系统严格 exactly-once。

官方协议及属性：https://langfuse.com/integrations/native/opentelemetry

## 关联与恢复
- trace_id 由 run_id 稳定派生，规划开始前建立，恢复沿用。
- 同一聊天不同任务各自拥有 Trace；群聊 conversation_id 与 previous_run_id 关联续作。
- 每次启动/恢复有执行段；节点、模型 HTTP 请求、工具、动作解析和独立验收有各自记录。
- 并行节点使用现有 copy_context 传播身份，各自拥有父级。DAG 依赖从检查点查询，调用树不代替依赖图。
- 审批等待不等于工具实际执行；复用已批准结果保留原 execution_id，标记 reused_result。
- 终态再次恢复不会新增模型或工具执行；原调度器仍可能记录 run.resumed 事件。
- 未关闭的记录在下次受运行锁保护的恢复中标为 INTERRUPTED。恢复时刻仅为结束上界，duration_unknown=true，页面不显示为精确执行耗时。
- 监控记录与 outbox 同库原子写入，但不与业务检查点跨库原子提交。运行事件可从检查点补充查询；崩溃窗口内尚未记录的调用结束可能缺失。监控不会重放任何动作。

## 数据口径
traces 存任务关联，observations 存开始/结束/父子/状态/usage，export_outbox 存导出状态。每次连接及时关闭，避免 Windows 文件锁。存储或导出故障不改变业务返回值，也不重试原业务函数。

Token 直接使用 API usage。缺失值显示 unknown_calls，不能按零处理。超时重试记录成不同请求；截断、空回复、动作格式错误、工具失败分别记录。父子 Span 时长不能相加作为总时间。费用未估算；主程序启动之前的聊天意图解析不在 Graph Trace 内。

## 验证
~~~powershell
python -m unittest tests.test_observability -q
~~~
可选依赖安装后，本机 OTLP 接收测试会实际解码 protobuf，核对 ID、时间、usage 及失败后重试；未安装则仅跳过该项。真实 DeepSeek 运行见 [验收证据](evidence/observability-real.json)。

未配置真实 Langfuse 项目密钥，因此不宣称云端页面已验收。Gradio 组件构建通过，不等于真实浏览器交互验收；任务 QA 测试通过也不等于生成软件已完成浏览器验收。

Failures 以英文错误卡片显示节点、Agent、轮次、操作、文件和失败原因；技术详情默认折叠。节点后来成功时标注 Earlier failure，保留原始失败状态，不把历史错误误报为当前故障。页面最多显示最近 50 条，完整记录仍在 Calls and DAG dependencies 中。

Calls and DAG dependencies 现包含可横向滚动的 SVG 任务依赖图。点击节点跳转到对应调用分组；节点显示 Agent、状态、轮次和已观测执行时间，箭头来自真实 dependencies。每条调用可展开查看参数/结果；Token、审批等待和复用结果有单独标注。未采集的耗时显示 N/A；图中的 Span 时长不替代正式任务耗时。完整 JSON 移到 Technical details。

可视化专项与监控相关测试共 32 项通过，Gradio 页面构建成功（115 个组件）。本轮本地文件浏览器预览被安全策略阻止，未宣称图节点点击已完成浏览器验收。

展示完善：内部 __planning__ 记录归入 Task / planning，不凭日志标识创建虚假 DAG 节点；明确写进计划的同名节点仍保留。只有同一父调用、Agent、轮次、模型及输入摘要匹配，并且后续请求实际成功时才标记 Recovered by retry。任务成功但无法定位具体重试时，只标注历史失败。卡片优先展示测试名与异常摘要；Recorded error output 保留记录到的原文。图节点去除下划线，保留整卡链接、悬停与键盘焦点高亮。41 项相关测试及页面构建通过，本次无新增真实 API 调用。

运行摘要改为状态徽标及六项响应式指标：总耗时、活跃执行、人工等待、模型请求、完成节点和返工轮次。Trace ID 与导出信息折叠到 Trace information；外部导出未启用时显示本地记录，不再误报 pending 提示。
