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
    run = subparsers.add_parser("run", help="启动一个多 Agent 任务（真实 HKGAI）")
    run.add_argument("--task", type=Path, default=PROJECT_ROOT / "tasks" / "word_count.json",
                     help="项目内的任务 JSON 路径，默认词频任务")
    run.add_argument("--max-revisions", type=int, choices=range(4), default=1,
                     help="整张图的返工预算，默认 1")
    run.add_argument("--workers", type=int, choices=range(1, 5), default=None, help="独立节点最大并行数，默认2；1为串行")
    run.set_defaults(handler=handle_run)
    for name, help_text, handler in (
        ("status", "查看运行状态", handle_status),
        ("resume", "恢复已有运行", handle_resume),
        ("metrics", "查看运行指标", handle_metrics),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--run-id", required=True, help="32 位运行 ID")
        command.set_defaults(handler=handler)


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


def handle_metrics(args):
    print_metrics(get_run_metrics(args.run_id))
    return 0


def result_exit_code(status):
    return 0 if status in {"SUCCEEDED", "WAITING_APPROVAL", "WAITING_HUMAN"} else 1
