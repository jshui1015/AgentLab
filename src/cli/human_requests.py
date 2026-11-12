"""CLI commands for listing and answering human requests."""
from src.application import human_requests as application
from src.cli.formatting import print_human_requests, print_request_decision


def add_human_request_commands(subparsers):
    requests = subparsers.add_parser("requests", help="查看人工澄清和审批请求")
    requests.add_argument("--run-id", required=True)
    requests.add_argument("--status", choices=(*application.REQUEST_STATUSES, "ALL"), default="PENDING",
                          help="默认只看待处理请求；ALL 查看全部")
    requests.set_defaults(handler=handle_requests)
    answer = subparsers.add_parser("answer", help="保存澄清回复，不自动恢复任务")
    answer.add_argument("--run-id", required=True)
    answer.add_argument("--request-id", required=True)
    answer.add_argument("--text", required=True)
    answer.set_defaults(handler=handle_answer)
    for name, help_text in (("approve", "保存批准决定，不执行工具"), ("reject", "保存拒绝决定")):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--run-id", required=True)
        command.add_argument("--request-id", required=True)
        command.add_argument("--reason", default=None)
        command.set_defaults(handler=handle_decision, decision=name)


def handle_requests(args):
    status = None if args.status == "ALL" else args.status
    print_human_requests(args.run_id, application.list_requests(args.run_id, status))
    return 0


def handle_answer(args):
    record = application.answer_request(args.run_id, args.request_id, args.text)
    print_request_decision(args.run_id, record)
    return 0


def handle_decision(args):
    record = application.decide_approval(args.run_id, args.request_id, args.decision, args.reason)
    print_request_decision(args.run_id, record)
    return 0
