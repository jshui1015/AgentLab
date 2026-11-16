"""Commands for Graph conversations, distinct from standalone assistant chat."""
from src.application import messaging
from src.cli.formatting import print_conversations, print_run_messages, print_message_sent


def add_messaging_commands(subparsers):
    command = subparsers.add_parser("create-scenario", help="Create a team from a course ZIP, role Markdown or a JSON roster")
    source = command.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive")
    source.add_argument("--roles-file", help="Path to the course role initialization Markdown")
    source.add_argument("--config", help="Path to the custom team JSON roster")
    command.add_argument("--scenario", choices=("software", "newsroom", "fund"))
    command.set_defaults(handler=handle_create_scenario)
    for name, help_text, handler in (
        ("conversations", "List visible run conversations", handle_conversations),
        ("messages", "List visible conversation messages", handle_messages),
        ("send", "Send a message to a paused run", handle_send),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--run-id", required=True)
        command.add_argument("--actor", choices=[messaging.CLI_HUMAN], default=messaging.CLI_HUMAN)
        if name != "conversations":
            command.add_argument("--conversation", required=True)
        if name == "send":
            command.add_argument("--to", action="append", help="Recipient ID; repeat --to for multiple recipients")
            command.add_argument("--text", required=True)
            command.add_argument("--start-task", action="store_true", help="Start a new Graph task from this group")
            continuation = command.add_mutually_exclusive_group()
            continuation.add_argument("--continue-latest", action="store_true", help="Reuse the latest verified delivery from this group as read-only inputs")
            continuation.add_argument("--continue-from", help="Reuse a specific verified run from this same group")
            command.add_argument("--message-id", help="Stable 32-character ID for retrying the same task request")
        command.set_defaults(handler=handler)


def handle_conversations(args):
    print_conversations(messaging.list_conversations(args.run_id, args.actor))
    return 0


def handle_messages(args):
    print_run_messages(messaging.list_visible_messages(args.run_id, args.actor, args.conversation))
    return 0


def handle_send(args):
    if args.start_task:
        from uuid import uuid4
        from src.application.group_tasks import launch
        from src.cli.runs import result_exit_code, show_run_result
        if args.to:
            raise ValueError("Group tasks are addressed to the whole group; omit --to")
        message_id = args.message_id or uuid4().hex
        print(f"Task message ID: {message_id}", flush=True)
        options = {"continue_latest": True} if args.continue_latest else {}
        if args.continue_from:
            options["continue_from"] = args.continue_from
        result = launch(args.run_id, args.actor, args.conversation, args.text, message_id, **options)
        if result.get("clarification"):
            print(result["clarification"])
            return 0
        show_run_result(result)
        if result.get("group_receipt_error"):
            print("Group receipt pending. Repeat send with the same --message-id to synchronize it.")
        return result_exit_code(result["status"])
    if args.message_id or args.continue_latest or args.continue_from or not args.to:
        raise ValueError("Normal messages require --to; --message-id is only for --start-task")
    message = messaging.send_message(args.run_id, args.actor, args.conversation, tuple(args.to), args.text)
    print_message_sent(message)
    return 0


def handle_create_scenario(args):
    from zipfile import BadZipFile

    from src.application.scenarios import create_group

    try:
        group_run_id, conversation_id = create_group(args.archive, args.scenario, config=args.config, roles_file=args.roles_file)
    except BadZipFile as exc:
        raise ValueError("Invalid scenario ZIP archive") from exc
    print(f"Group run ID: {group_run_id}")
    print(f"Conversation ID: {conversation_id}")
    return 0
