"""CLI commands for listing and answering human requests."""
from src.application import human_requests as application
from src.cli.formatting import print_human_requests, print_request_decision


def add_human_request_commands(subparsers):
    requests = subparsers.add_parser("requests", help="List clarification and approval requests")
    requests.add_argument("--run-id", required=True)
    requests.add_argument("--status", choices=(*application.REQUEST_STATUSES, "ALL"), default="PENDING",
                          help="Show pending requests by default; use ALL to show every request")
    requests.set_defaults(handler=handle_requests)
    answer = subparsers.add_parser("answer", help="Save a clarification answer")
    answer.add_argument("--run-id", required=True)
    answer.add_argument("--request-id", required=True)
    answer.add_argument("--text", required=True)
    answer.set_defaults(handler=handle_answer)
    for name, help_text in (("approve", "Save an approval decision"), ("reject", "Save a rejection decision")):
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
