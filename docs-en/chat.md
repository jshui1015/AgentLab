# Free-form CLI chat

> English counterpart of [the source document](../docs/chat.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Configure HKGAI or DeepSeek with LLM_PROVIDER at the project root:

```bash
python -m src.cli.app chat
```

Messages call the real selected provider and consume quota (the original course configuration used AI_REVIEW_* for HKGAI). Ordinary Q&A needs no Docker; code execution does. Ask/follow up naturally or request new code/documents. Users see prose; Supervisor internally uses structured intent.

## Sessions and commands

Startup prints an ID; completed turns persist in runs/chats/<session-ID>/conversation.sqlite. Continue after closing the terminal:

```bash
python -m src.cli.app chat --session-id <会话ID>
```

| Command | Behavior |
| --- | --- |
| /help | List commands |
| /history | Show saved turns |
| /clear | Clear context for subsequent messages |
| /run tasks/word_count.json | Run existing configuration through application.runs |
| /run tasks/python_heap.json --max-revisions 1 | Explicit task/revision budget |
| /exit, /quit, Ctrl+D | Exit, retain completed turns |
| Ctrl+C | Interrupt/exit 130, retain completed turns |

Blank lines/local commands do not call models. Failed requests/invalid responses do not save partial turns; retry by entering a message. Connection failures are not automatically retried; structured intent/tool repairs are bounded. Failed research may choose alternatives within its remaining call budget.

Logs contain session/messages, not configuration keys, and are ignored runtime data. User content is retained and sent as later model context.

## Context and boundaries

- Send system prompt, current question and up to 20 complete recent turns, further bounded to 64000 characters. Full history stays local without automatic summarization.
- Input limit: 16000 characters. Sessions are independent; models cannot automatically read other histories, files or private conversations.
- A session write lock surrounds loading latest history and atomically saving the completed turn. Concurrent writers receive a busy error.
- Stable knowledge answers directly; external facts use the [3-call research loop](chat-research.md); new delivery requests use validated [natural-language tasks](natural-language-tasks.md). /run remains available.
- Explicit /run execution logs and chat history remain separate; its result is not automatically model context. Query status/metrics by run ID.
- Automatic tasks may read [explicitly authorized project TXT/MD](chat-inputs.md) and produce isolated new artifacts, not arbitrary local reads, arbitrary repository editing, self-approval or background concurrent chats. Humans decide through CLI/Gradio.

assistant.py owns natural-language planning; chat.py exposes create_chat/resume_chat and ChatSession.reply/history/clear; cli/chat.py handles terminal interaction. Gradio already shares these APIs.

## Tests

```bash
python -m unittest discover -s tests -p test_chat.py -v
python -m unittest discover -s tests -v
```

No real model: covers multiple turns, cross-instance resume, rollback, context budgets, clear, CLI commands and explicit task dispatch.
