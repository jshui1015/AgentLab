# 自由对话 CLI

> 文档核对：2026-11-17。统一聊天按 LLM_PROVIDER 选 HKGAI 或 DeepSeek，支持问答、查证、任务与澄清。群聊另有持久会话和关联子运行，不与普通聊天历史混为一体。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

在项目根目录配置 HKGAI 或 DeepSeek（LLM_PROVIDER）后运行：

```bash
python -m src.cli.app chat
```

使用现有 `AI_REVIEW_*` 配置，每条普通消息调用真实 HKGAI 并消耗额度。普通问答无需 Docker；自动执行代码任务需要 Docker。输入自然语言即可连续提问和追问，或要求创建全新的代码/文档。用户看到普通文本；内部 Supervisor 使用结构化意图区分问答、澄清和执行。

## 会话与命令

启动后打印会话 ID，已完成的轮次保存到 `runs/chats/<会话ID>/conversation.sqlite`。可关闭终端后继续：

```bash
python -m src.cli.app chat --session-id <会话ID>
```

| 聊天内命令 | 行为 |
| --- | --- |
| `/help` | 查看命令 |
| `/history` | 展示该会话全部已保存的问答 |
| `/clear` | 清空当前会话问答；下一条消息不再携带旧上下文 |
| `/run tasks/word_count.json` | 通过 application.runs 执行现有任务配置 |
| `/run tasks/python_heap.json --max-revisions 1` | 显式指定任务与返工预算 |
| `/exit`、`/quit`、Ctrl+D | 正常退出，保留已完成轮次 |
| Ctrl+C | 中断并退出，返回 130，保留已完成轮次 |

空行和本地命令不调用模型。网络失败或无效回复不保存半轮问答，可再次输入消息；聊天不会重试模型连接失败；结构化意图与工具参数错误允许有限次数的模型修正调用。搜索失败可以在同一轮剩余预算内选择其他查询或页面。

对话记录只包含会话标识和用户/助手消息，不保存配置密钥。记录属于本地运行数据，不纳入 Git；用户在聊天中输入的内容会作为历史保存，并在后续对话中发送给 HKGAI。

## 上下文与执行边界

- 每次发送系统提示、当前问题，以及最近最多 20 轮完整问答；按 64000 字符预算进一步裁剪旧轮次。完整历史仍保存在本地，不会自动总结。
- 单条输入最多 16000 字符。会话之间的历史独立，模型不会自动读取其他会话、任务文件或私聊。
- 每轮在会话写锁下读取最新历史并原子保存，防止两个进程覆盖已完成的轮次。同会话正在请求模型时，其他写操作会报占用。
- 稳定知识直接回答；需要外部信息的问答自动进入最多3次联网调用的 [查证循环](chat-research.md)；明确的全新代码/文档请求经结构化规划和校验后，自动交给现有任务系统执行。仍可显式使用 `/run`。详见 [自然语言任务](natural-language-tasks.md)。
- `/run` 的任务日志和聊天历史分别保存，任务结果不会自动加入模型上下文；可通过任务的 status / metrics 命令查询。
- 自动任务可读取 [用户明确授权的项目内TXT/MD文件](chat-inputs.md)，生成全新的隔离产物；当前不支持自然语言修改现有项目、任意读取本地文件、自动审批或后台并发聊天。Graph 已支持工具审批等待和恢复，但审批决定由用户通过 CLI 或 Gradio 提交，不能由模型自动批准。

自然语言任务入口位于 `src/application/assistant.py`；基础会话接口位于 `src/application/chat.py`（`create_chat`、`resume_chat`、`ChatSession.reply/history/clear`），终端循环位于 `src/cli/chat.py`，Gradio 已复用这些应用接口。

## 测试

```bash
python -m unittest discover -s tests -p test_chat.py -v
python -m unittest discover -s tests -v
```

专项测试不调用真实模型，覆盖多轮上下文、跨实例恢复、错误回滚、上下文预算、清空历史、CLI 命令及显式任务分派。
