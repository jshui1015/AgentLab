# 自然语言应用控制修复（2026-12-06）

## 行为

应用控制不再要求用户说出 app、网站、上线等预设关键词。有当前对话上下文时，常见明确短指令使用快速路径，其余表达由当前配置的 DeepSeek/HKGAI 输出结构化意图。模型读取最近六条对话、缓存的部署状态，以及当前任务是否在执行，不调用 Docker 检查状态来分类。

例如“先别让它跑着了”可识别为停止当前应用，“再看一眼刚才那个页面”可识别为打开；普通提问、翻译和新增功能继续走原聊天/任务流程。

目标不明确、其他电脑上的应用、多应用请求返回澄清，即使模型返回 action=none/target=ambiguous，也不会误建新任务。运行任务和部署应用分开判断。当前没有通过对话取消 Graph 任务的能力，会明确回复不支持，不宣称已取消。

## 运行约束

- 模型只可返回受校验的 action 和 target，不可提供命令、URL 或运行 ID。重复 JSON 字段和非法枚举均拒绝。
- 格式不合法最多修正一次；仍不合法或 API 失败时显示错误反馈，不执行操作。DeepSeek JSON 模式的系统提示明确包含 JSON。
- 实际操作只使用运行时绑定的当前对话交付，忽略未创建任务的 QUEUED/NEEDS_CLARIFICATION 占位回执。
- 相同群聊消息 ID 的重复请求直接复用持久化回复，不再次调用模型或重复启停。
- 私聊/CLI 聊天和群聊/Gradio 共用这一控制路径。输入长度和上下文有上限，避免以截断后的部分请求执行操作。

## 验证

最终真实 DeepSeek Flash 意图测试 12/12 通过，覆盖中英文代词、停止/启动/打开/状态、普通问答、新需求、其他应用、任务与应用消歧、翻译和多应用请求。此次真实 API 测试只做分类，没有启停用户实际应用；控制接口调用、消息持久化及幂等通过隔离的集成测试验证。

相关回归 120 项：116 通过、4 跳过。早期失败保留在证据目录：JSON 模式缺少必要提示、歧义目标错误回落，以及一次非法枚举均已分别修复。

证据：`docs/evidence/semantic-app-controls-20261206/`，最新完整评测在 final-bounded/。

可复跑命令（使用配置中的真实 API，不执行应用启停）：

```powershell
python scripts/check_semantic_app_controls.py --cases docs/evidence/semantic-app-controls-20261206/attempt-1/real-deepseek-cases.json --output runs/semantic-control-evaluation-new
```

如果 Gradio 仍运行在修改前启动的 Python 进程，需要重启以加载新代码。
