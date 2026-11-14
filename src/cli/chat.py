"""Interactive conversation commands; business logic stays in application."""
import argparse
from pathlib import Path
import shlex

from src.application.assistant import create_assistant as create_chat, resume_assistant as resume_chat
from src.application.runs import start_run
from src.cli.formatting import print_chat_message, show_error, show_run_result, print_research_event

HELP = """命令：
  /help                     查看帮助
  /history                  查看本会话历史
  /clear                    清空本会话历史
  /run tasks/example.json   执行已有任务配置（真实模型与工具）
  /exit 或 /quit            退出（也可按 Ctrl+D）
普通问题直接回答；实时信息自动搜索；代码/文档任务自动执行，可明确指定项目内TXT/MD输入。
/run 仍可显式运行已有任务。"""


def add_chat_commands(subparsers):
    chat = subparsers.add_parser("chat", help="与 HKGAI 连续自由对话")
    chat.add_argument("--session-id", help="继续已有聊天会话")
    chat.set_defaults(handler=handle_chat)


def _run_task(command):
    parser = argparse.ArgumentParser(prog="/run", exit_on_error=False)
    parser.add_argument("task", type=Path)
    parser.add_argument("--max-revisions", type=int, choices=range(4), default=1)
    try:
        args = parser.parse_args(shlex.split(command)[1:])
    except (argparse.ArgumentError, ValueError) as exc:
        show_error(str(exc))
        return
    except SystemExit:
        return  # Invalid slash arguments must not terminate the conversation.
    result = start_run(args.task, args.max_revisions)
    show_run_result(result)


def handle_chat(args):
    session = resume_chat(args.session_id) if args.session_id else create_chat()
    session.on_task_started = lambda run_id: print(
        f"已启动任务：{run_id}；可在另一终端用 status --run-id 查询进展。", flush=True)
    session.on_research_event = print_research_event
    print(f"聊天会话 ID：{session.session_id}")
    print(f"继续会话：python -m src.cli.app chat --session-id {session.session_id}")
    print("已连接 HKGAI 配置；发送消息会调用真实模型并消耗额度。")
    print(HELP)
    try:
        while True:
            try:
                text = input("你：").strip()
            except EOFError:
                print("\n会话已保存，再见。")
                return 0
            if not text:
                continue
            if text in {"/exit", "/quit"}:
                print("会话已保存，再见。")
                return 0
            try:
                if text == "/help":
                    print(HELP)
                elif text == "/clear":
                    session.clear()
                    print("本会话历史已清空。")
                elif text == "/history":
                    history = session.history()
                    if not history:
                        print("当前没有聊天记录。")
                    for message in history:
                        print_chat_message("你" if message["role"] == "user" else "助手", message["content"])
                elif text.split(maxsplit=1)[0] == "/run":
                    _run_task(text)
                elif text.startswith("/"):
                    show_error("未知命令；输入 /help 查看帮助。")
                else:
                    print_chat_message("助手", session.reply(text))
            except (OSError, TypeError, ValueError) as exc:
                show_error(str(exc))
                print("本轮未完成；可重新输入消息，或用 /exit 退出。")
    except KeyboardInterrupt:
        print("\n对话已中断，已完成的轮次已保存。")
        return 130
