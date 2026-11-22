"""Read-only trace inspection and explicit optional export."""
import json

def add_trace_commands(subparsers):
    parser = subparsers.add_parser("trace", help="Inspect a task execution trace")
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=_show)
    parser = subparsers.add_parser("trace-export", help="Retry pending Langfuse telemetry export")
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=_export)

def _show(args):
    from src.application.traces import get_run_trace
    print(json.dumps(get_run_trace(args.run_id), ensure_ascii=False, indent=2))
    return 0

def _export(args):
    from src.application.traces import export_run_trace
    result = export_run_trace(args.run_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["status"] == "pending" else 0
