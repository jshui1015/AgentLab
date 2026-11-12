"""Unified AgentLab command-line interface."""
import argparse

from src.cli.runs import add_run_commands
from src.cli.chat import add_chat_commands
from src.cli.human_requests import add_human_request_commands
from src.cli.messaging import add_messaging_commands
from src.cli.formatting import show_error


def build_parser():
    parser = argparse.ArgumentParser(prog="agentlab", description="AgentLab 多 Agent 协作系统")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_run_commands(subparsers)
    add_chat_commands(subparsers)
    add_human_request_commands(subparsers)
    add_messaging_commands(subparsers)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        show_error("操作已中断；可查询最后检查点，是否可恢复以 status 输出为准。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
