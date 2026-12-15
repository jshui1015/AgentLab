"""CLI handlers for run lifecycle operations."""
from pathlib import Path

from src.application.runs import (
    PROJECT_ROOT,
    get_run_metrics,
    get_run_status,
    resume_run,
    start_run,
)
from src.cli.formatting import print_metrics, print_status, show_run_result


def add_run_commands(subparsers):
    run = subparsers.add_parser("run", help="Run a multi-agent task with the configured model")
    run.add_argument("--task", type=Path, default=PROJECT_ROOT / "tasks" / "word_count.json",
                     help="Task JSON path in the project (default: word count)")
    run.add_argument("--max-revisions", type=int, choices=range(4), default=1,
                     help="Graph-wide revision budget (default: 1)")
    run.add_argument("--workers", type=int, choices=range(1, 5), default=None, help="Maximum parallel nodes (default: 2; use 1 for serial execution)")
    run.set_defaults(handler=handle_run)
    for name, help_text, handler in (
        ("status", "Show run status", handle_status),
        ("resume", "Resume an existing run", handle_resume),
        ("pause", "Request a safe boundary pause for a running task", handle_pause),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--run-id", required=True, help="32-character run ID")
        command.set_defaults(handler=handler)
    metrics_cmd = subparsers.add_parser("metrics", help="Show run metrics and optional conversation interaction metrics")
    metrics_cmd.add_argument("--run-id", help="32-character run ID")
    metrics_cmd.add_argument("--conversation", help="Conversation key (e.g. group:<id> or chat:<session_id>)")
    metrics_cmd.set_defaults(handler=handle_metrics)


def handle_run(args):
    options = {"max_workers": args.workers} if getattr(args, "workers", None) is not None else {}
    result = start_run(args.task, args.max_revisions, **options)
    show_run_result(result)
    return result_exit_code(result["status"])


def handle_status(args):
    print_status(get_run_status(args.run_id))
    return 0


def handle_resume(args):
    result = resume_run(args.run_id)
    show_run_result(result)
    return result_exit_code(result["status"])


def handle_pause(args):
    from src.application.conversation_service import request_pause_run
    info = request_pause_run(args.run_id)
    print(f"Pause requested for run {info['run_id']} (message {info['message_id']}).")
    print(f"The task will pause safely at the next step boundary. Resume later with: python -m src.cli.app resume --run-id {info['run_id']}")
    return 0


def handle_metrics(args):
    if not args.run_id and not getattr(args, "conversation", None):
        raise ValueError("Provide --run-id, --conversation, or both.")
    if args.run_id:
        print_metrics(get_run_metrics(args.run_id))
    if getattr(args, "conversation", None):
        from src.application.conversation_service import format_interaction_metrics, interaction_metrics
        data = interaction_metrics(args.conversation)
        print(f"Conversation: {args.conversation}")
        print(format_interaction_metrics(data))
    return 0


def result_exit_code(status):
    return 0 if status in {"SUCCEEDED", "WAITING_APPROVAL", "WAITING_HUMAN"} else 1
