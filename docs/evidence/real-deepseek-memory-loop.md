# 跨任务经验闭环实验

日期为 2026-11-18。两项任务均通过 Gradio 和 CLI 普通自然语言聊天共用的 Assistant 入口发起，使用本机配置的真实 DeepSeek `deepseek-flash`，并由 Graph 执行和验收。两次使用不同聊天会话，任务 B 没有收到任务 A 的聊天历史或文件作为输入。

## 结果

| 运行 | Run ID | 验收 | 成功节点 | 返工 | Graph 总耗时 |
|---|---|---|---:|---:|---:|
| A · Unicode 姓名去重 | `f6c4ca4899f741718a34bf714806285a` | SUCCEEDED | 2/2 | 1 | 39.72 s |
| B · 新名单与独立核对 | `f70eb8566745429db128a9ff2dbee52f` | SUCCEEDED | 2/2 | 0 | 28.79 s |

### A · 失败、返工与自动写回

- 实验开始时使用空的隔离 SQLite 库。为了可复现，只在实验进程中替换 A 第一轮 `names_report.md` 的写入内容，故意保留 `Straße` 和 `STRASSE`。Coder、Verifier 和调度器按正常流程运行，验收结论由真实 DeepSeek 产生。
- 第一轮 `write_file` 和 `finish` 成功执行，但局部 Verifier 发现结果有四项，并指出缺少 Unicode 大小写折叠的重复项核对。它返回了返工请求，调度器将第一轮结果标为失效。第二轮重写报告，交付 `bob、ALICE、Straße`，随后通过独立整体验收。
- Graph 自动为 `coder` 写回第一轮失败经验。记忆 ID 为 `mem_433cf00a0c69081018014944177988d18a812e74b10396335bc8eff701e4d9c2`，状态为 `INVALIDATED`。经验摘要保存了实际验收反馈，说明 `Straße` 与 `STRASSE` 折叠到同一键，最终只应保留首次出现的原始拼写。

### B · 检索、实际操作与验收

- B 从只含 A 自动写回记录的独立副本启动。复制时核对了每条记录的原始 ID，排除了其他 B 尝试写入的经验。B 使用新名单 `Maße、MASSE、Café、CAFÉ、Tea`。用户请求要求引用一条合适的失败经验并展示它启发的具体检查，未提供 A 的运行 ID 或失败详情。
- B 的 `coder` 检索到了上述记忆。检查点显示经验已注入，并在发送给 DeepSeek 的请求边界核对了该记忆 ID。随后实际执行 `write_file` 和 `finish`，交付 `names_audit.md`。
- 报告引用 A 的运行 ID，复述重复项错误，并把同一检查用到新输入。报告给出 `Maße.casefold()` 与 `MASSE.casefold()` 都是 `masse`，因此去掉后出现的 `MASSE`，保留原拼写 `Maße`。最终名单是 `Maße、Café、Tea`。
- Graph 的独立验收通过。随后用宿主 Python 重新计算两组期望名单并核对实际交付文件，也校对了 B 中列出的折叠键。宿主复核发生在 Graph 结束后。两项文本任务的 Graph 验收未执行 Docker Python。

## 其他尝试与验证范围

- 代码版 A 曾因本机 Docker 引擎不可用而失败。文本版 A 有一次直接写出了正确结果，未发生返工，因此采用可复现的受控缺陷。验证过程中也修正了自然语言规划提示中 JSON 层级、初始依赖和文件归属的歧义。
- B 起初有两次正确交付，模型未承认使用了已注入的经验。另有一次在计划阶段因错误文件归属停止，一次虽获模型验收却留下一个错误的折叠键。上表记录的是复核后通过的链路。
- 本实验验证自动写回、跨会话检索和一次可追踪的经验应用。B 明确要求使用相关经验，且这两项任务没有设置同题无记忆对照，因此不能用本实验估计记忆对质量或耗时的因果影响。基准开关对照见 [真实记忆 A/B 报告](memory-ab-real-20261118/README.md)。

## 本地复核

用 `python -m src.cli.app status --run-id RUN_ID` 查看状态，用 `python -m src.cli.app metrics --run-id RUN_ID` 查看指标。Memory Lab 的已有运行查询可查看记忆事件。完整的本地运行记录位于对应的 `runs/RUN_ID/`，交付文件哈希如下。

- `names_report.md` SHA-256 `9d5c667850bd700fe54e31f07ff7bb537155620629ff9cd2b92d51a748fe061e`
- `names_audit.md` SHA-256 `5b62280bceef35023b3b80c36f3a2bfcb68730836de7c4f42e95cfc304461bb8`
