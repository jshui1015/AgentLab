"""Unified AgentLab command-line interface."""
import argparse

from src.cli.runs import add_run_commands
from src.cli.chat import add_chat_commands
from src.cli.human_requests import add_human_request_commands
from src.cli.messaging import add_messaging_commands
from src.cli.formatting import show_error


def build_parser():
    parser = argparse.ArgumentParser(prog="agentlab", description="AgentLab multi-agent collaboration system")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_run_commands(subparsers)
    add_chat_commands(subparsers)
    add_human_request_commands(subparsers)
    add_messaging_commands(subparsers)
    from src.cli.traces import add_trace_commands
    add_trace_commands(subparsers)
    from src.cli.memory import add_memory_commands
    add_memory_commands(subparsers)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        show_error("Interrupted. Use status to inspect the latest checkpoint and check whether it can be resumed.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
