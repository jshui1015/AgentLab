# Coder 执行中主动澄清

> 文档核对：2026-11-17。request_clarification 是 Coder 执行工具循环的暂停动作。回复和审批都由同一应用层对接人工服务；恢复保持原节点、成员和 attempt。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

Coder 可在无法从任务描述或输入文件判断、且会影响交付的问题上返回：

```json
{"name":"request_clarification","arguments":{"question":"销量相同时按名称还是原始顺序排序？"}}
```

question 必须是唯一参数，且为非空字符串。动作由工具循环交给 HumanApprovalService，普通工具继续经 ToolExecutor 执行。模型收到文件或网页中的问题文本，并不会自动生成授权；是否提问由本次任务的实际交付需要决定。

首次提问进入 WAITING_HUMAN，保存请求ID、原动作、模型历史、工作区及原执行轮次，CLI正常退出。

```bash
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app answer --run-id <运行ID> --request-id <请求ID> --text "销量相同时按品类名称排序"
python -m src.cli.app resume --run-id <运行ID>
```

未回答时恢复，继续等待同一请求，不增加工具步骤、节点执行次数或轮次。回答后恢复，核对请求类型、任务、子任务、Agent、轮次与问题；只有ANSWERED且回复非空才作为成功ToolResult交给原Coder。澄清完成计一次步骤，记录ANSWERED事件并清除pending。已完成运行再次恢复不会重新调用Coder或投递回复。身份、问题或状态异常时停止执行，不能继续生成产物。

范围仅限Coder工具循环内主动提问，暂不增加Supervisor/Researcher主动澄清。

验证：`python -m unittest tests.test_graph_clarification -v`。测试替换模型，使用真实CLI、Graph、SQLite和ToolExecutor跨进程验证销量并列排序：读文件后暂停、未回答恢复保持现场、CLI回答后新进程恢复、原轮次生成按名称排序的report.md；只读一次输入、只完成一次澄清，已完成运行恢复不重复投递。另外覆盖非法参数和请求身份/状态篡改拒绝。该自动化验收不使用真实HKGAI。

本次验证：新增3项测试通过（包含多组参数及身份篡改子场景）。全量运行263项，6处Docker相关失败；独立Docker探测提示当前WSL未启用Docker Desktop集成。澄清跨进程验收不依赖Docker或真实HKGAI，已通过。

## Verifier修复及真实HKGAI验收

Verifier按交付物分流：文档只允许读取和结论动作，由程序提供真实输入、交付物及已回答的澄清事件，模型独立核对；代码交付仍必须在副本上编写并实际运行独立Docker测试。HKGAI已实测支持JSON对象输出模式，Verifier调用complete_json；字段、权限和测试结果仍由Python严格校验。格式/动作错误最多修复两次，第三次失败停止；连接失败、空回复或截断由模型适配器报错后立即停止，不盲目重试。

真实协商还发现模型把协商动作列表误当作执行工具列表而拒绝澄清任务。已在协商提示中明确：Coder执行阶段支持request_clarification，应先接受任务，再读取文件并提问。

真实运行 `052c302e7507443f980c401e5dd13b09` 全链路SUCCEEDED：提问暂停退出、未回答恢复保持同一现场、CLI回答、新进程原轮次继续、局部和最终Verifier通过。报告按图书7、文具7、食品6排序；原工具事件保持，澄清结果只投递一次，完成后再次恢复事件不增加。独立代码Verifier另用真实HKGAI编写边界测试并在Docker执行PASS，确认代码验收没有被跳过。

成功证据：[real-hkgai-verifier-fixed.json](evidence/real-hkgai-verifier-fixed.json)。同一旧报告的直接真实复验见[文档验收](evidence/real-hkgai-verifier-document-fix.json)，真实模型编写并运行的代码测试见[代码验收](evidence/real-hkgai-verifier-code-fix.json)。最终确定性回归266项全部通过；与上述真实模型验收分别记录。
