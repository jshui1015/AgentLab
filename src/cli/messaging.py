"""Commands for Graph conversations, distinct from standalone assistant chat."""
from src.application import messaging
from src.cli.formatting import print_conversations, print_run_messages, print_message_sent


def add_messaging_commands(subparsers):
    for name, help_text, handler in (
        ("conversations", "查看当前用户可访问的运行会话", handle_conversations),
        ("messages", "查看当前用户在会话中可见的消息", handle_messages),
        ("send", "向安全暂停的运行会话保存消息", handle_send),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--run-id", required=True)
        command.add_argument("--actor", choices=[messaging.CLI_HUMAN], default=messaging.CLI_HUMAN)
        if name != "conversations":
            command.add_argument("--conversation", required=True)
        if name == "send":
            command.add_argument("--to", action="append", required=True, help="接收者ID，可重复使用 --to")
            command.add_argument("--text", required=True)
        command.set_defaults(handler=handler)


def handle_conversations(args):
    print_conversations(messaging.list_conversations(args.run_id, args.actor))
    return 0


def handle_messages(args):
    print_run_messages(messaging.list_visible_messages(args.run_id, args.actor, args.conversation))
    return 0


def handle_send(args):
    message = messaging.send_message(args.run_id, args.actor, args.conversation, tuple(args.to), args.text)
    print_message_sent(message)
    return 0
