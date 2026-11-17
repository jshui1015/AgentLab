"""Interactive conversation commands; business logic stays in application."""
import argparse
from pathlib import Path
import shlex

from src.application.assistant import create_assistant as create_chat, resume_assistant as resume_chat
from src.application.runs import start_run
from src.cli.formatting import print_chat_message, show_error, show_run_result, print_research_event

HELP = """Commands:
  /help                     Show help
  /history                  Show chat history
  /clear                    Clear chat history
  /run tasks/example.json   Run a saved task with the configured model and tools
  /exit or /quit            Exit (or press Ctrl+D)
Ask questions, search for current information, or request code and documents. You can reference project .txt and .md inputs.
Use /run to run a saved task explicitly."""


def add_chat_commands(subparsers):
    chat = subparsers.add_parser("chat", help="Chat with the configured model")
    chat.add_argument("--session-id", help="Resume a chat session")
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
        f"Task started: {run_id}. Use status --run-id in another terminal to check progress.", flush=True)
    session.on_research_event = print_research_event
    print(f"Chat session ID: {session.session_id}")
    print(f"Resume chat: python -m src.cli.app chat --session-id {session.session_id}")
    print("Messages use the configured model API quota.")
    print(HELP)
    try:
        while True:
            try:
                text = input("You: ").strip()
            except EOFError:
                print("\nChat saved.")
                return 0
            if not text:
                continue
            if text in {"/exit", "/quit"}:
                print("Chat saved.")
                return 0
            try:
                if text == "/help":
                    print(HELP)
                elif text == "/clear":
                    session.clear()
                    print("Chat history cleared.")
                elif text == "/history":
                    history = session.history()
                    if not history:
                        print("No messages yet.")
                    for message in history:
                        print_chat_message("You" if message["role"] == "user" else "Assistant", message["content"])
                elif text.split(maxsplit=1)[0] == "/run":
                    _run_task(text)
                elif text.startswith("/"):
                    show_error("Unknown command. Enter /help.")
                else:
                    print_chat_message("Assistant", session.reply(text))
            except (OSError, TypeError, ValueError) as exc:
                show_error(str(exc))
                print("This turn did not complete. Retry or use /exit.")
    except KeyboardInterrupt:
        print("\nChat interrupted. Completed turns were saved.")
        return 130
