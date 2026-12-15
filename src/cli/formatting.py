"""Plain terminal presentation; no model calls or persistence."""
import sys
import unicodedata
import re


def _text(value):
    if value is None:
        return "N/A"
    # Keep file names/model errors from injecting terminal escape sequences.
    return "".join(c if not unicodedata.category(c).startswith("C") else " " for c in str(value))


def _width(value):
    return sum(0 if unicodedata.combining(c) else
               2 if unicodedata.east_asian_width(c) in {"W", "F"} else 1 for c in value)


def _table(headers, rows):
    rows = [[_text(value) for value in row] for row in [headers, *rows]]
    widths = [max(_width(row[i]) for row in rows) for i in range(len(headers))]
    def line(row):
        return " | ".join(value + " " * (width - _width(value)) for value, width in zip(row, widths))
    return "\n".join([line(rows[0]), "-+-".join("-" * width for width in widths),
                      *(line(row) for row in rows[1:])])


def _paths(values):
    return ", ".join(values) if values else "—"


def format_seconds(value):
    return "N/A" if value is None else f"{value:.2f} s"


def format_rate(value):
    return "N/A" if value is None else f"{value:.2%}"


def show_error(message):
    print(f"Error: {_text(message)}", file=sys.stderr)


def _format_layers_line(summary):
    layers = (summary or {}).get("layers")
    if not isinstance(layers, dict):
        return ""
    order = (("L1 structural", "structural"), ("L2 execution", "execution"),
             ("L3 behavioral", "behavioral"), ("L4 scoring", "independent_scoring"))
    parts = [f"{label}={layers[key]['status']}" for label, key in order if isinstance(layers.get(key), dict)]
    return " · ".join(parts)


def show_run_result(result):
    print(f"Run ID: {_text(result['run_id'])}")
    print(f"Task status: {_text(result['status'])}")
    if "validation_summary" in result:
        summary = result["validation_summary"]
        print("Artifact validation: " + _text(summary["artifact_validation"]))
        if summary.get("delivery_status"):
            print("Delivery status: " + _text(summary["delivery_status"]))
        layer_line = _format_layers_line(summary)
        if layer_line:
            print("Verification layers: " + _text(layer_line))
    print(f"Output directory: {_text(result['workspace'])}")
    deployment = result.get("deployment") or {}
    if deployment:
        from src.application.app_controls import delivery_text
        note=delivery_text(deployment)
        if note:
            note=re.sub(r"\[([^\]]+)\]\(([^)]+)\)",r"\1: \2",note).replace("**","")
            print("\n".join(_text(line) for line in note.splitlines()))
    if result.get("error"):
        show_error(result["error"])
    if result["status"] in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
        print(f"Review requests: python -m src.cli.app requests --run-id {result['run_id']}")
    print(f"Check status: python -m src.cli.app status --run-id {result['run_id']}")


def print_status(snapshot):
    print(f"Run ID: {_text(snapshot['run_id'])}")
    print(f"Task status: {_text(snapshot['status'])}")
    if snapshot.get("delivery_status"):
        print(f"Delivery status: {_text(snapshot['delivery_status'])}")
    layer_line = _format_layers_line(snapshot.get("validation_summary"))
    if layer_line:
        print(f"Verification layers: {_text(layer_line)}")
    print(f"Checkpoint phase: {_text(snapshot['checkpoint_phase'])}")
    print(f"Safe to resume: {'yes' if snapshot['can_resume'] else 'no'}")
    print(f"Output directory: {_text(snapshot['workspace'])}")
    print("Status reflects the last persisted checkpoint.")
    nodes = snapshot["subtasks"]
    if nodes:
        print(_table(["Subtask ID", "Role", "Status", "Attempts", "Inputs", "Outputs"], [
            [n["id"], n.get("assigned_agent_id"), n["status"], n.get("attempt_count", 0),
             _paths(n.get("input_files", [])), _paths(n.get("output_files", []))] for n in nodes]))
    else:
        print("No subtasks recorded.")
    if snapshot["requires_review"]:
        print(f"Manual review required: {_text(snapshot['checkpoint_phase'])}. Automatic replay is disabled.")
    if snapshot["checkpoint_phase"] is None:
        print("No resumable checkpoint. Status is from the graph report.")
    if snapshot.get("error"):
        print(f"Current error: {_text(snapshot['error'])}")
    for node_id, error in snapshot.get("node_errors", {}).items():
        print(f"Subtask {_text(node_id)} Error: {_text(error)}")


def print_metrics(metrics):
    counts = metrics["node_status_counts"]
    total = metrics["node_count"]
    succeeded = metrics["succeeded_node_count"]
    waiting = sum(count for state, count in counts.items() if state.startswith("WAITING_"))
    rate = format_rate(metrics["completion_rate"])
    if metrics["completion_rate"] is not None:
        rate += f" ({succeeded}/{metrics['terminal_node_count']})"
    print(f"Run ID: {_text(metrics['run_id'])}")
    print(_table(["Metric", "Value"], [
        ["Task status", metrics["status"]],
        ["Total nodes", total],
        ["Terminal nodes", metrics["terminal_node_count"]],
        ["Succeeded", succeeded],
        ["Failed", counts.get("FAILED", 0)],
        ["Cancelled", counts.get("CANCELLED", 0)],
        ["Waiting", waiting],
        ["Awaiting approval", counts.get("WAITING_APPROVAL", 0)],
        ["Awaiting input", counts.get("WAITING_HUMAN", 0)],
        ["Subtask completion rate", rate],
        ["Total attempts", metrics["execution_count"]],
        ["Revisions", metrics["revision_count"]],
        ["Process elapsed time", format_seconds(metrics["process_elapsed_seconds"])],
        ["Total elapsed time (including waits)", format_seconds(metrics.get("total_elapsed_seconds"))],
        ["Active execution time", format_seconds(metrics.get("active_elapsed_seconds"))],
        ["Human wait time", format_seconds(metrics.get("human_wait_elapsed_seconds"))],
    ]))
    print("Completion rate = succeeded nodes / terminal nodes (succeeded, failed, cancelled).")


def print_chat_message(speaker, content):
    text = "".join(c if c in "\n\t" or not unicodedata.category(c).startswith("C") else " "
                   for c in content)
    print(f"{speaker}: {text}")


def print_human_requests(run_id, requests):
    print(f"Run ID: {_text(run_id)}")
    if not requests:
        print("No matching human requests.")
        return
    print(_table(["Request ID", "Type", "Subtask", "Agent", "Attempt", "Status"], [
        [r["id"], r["kind"], r.get("subtask_id"), r["requesting_agent_id"], r["attempt"], r["status"]]
        for r in requests]))
    for record in requests:
        print(f"\nRequest {_text(record['id'])}: {_text(record['question'])}")
        if record.get("action_name"):
            import json
            print(f"Action: {_text(record['action_name'])}")
            arguments = record.get("action") or {}
            hidden = {"permission_binding"} | ({"runtime_binding"} if record["action_name"] == "run_python" else set())
            displayed = {k: v for k, v in arguments.items() if k not in hidden}
            print(f"Arguments: {_text(json.dumps(displayed, ensure_ascii=False, sort_keys=True))}")
            print(f"Target: {_text(record.get('target'))}")
            if arguments.get("permission_binding"):
                scope = json.loads(arguments["permission_binding"])
                print(f"One-time permission: {_text(scope['tool'])}, approved target: {_text(scope['target'])}")
                print(f"Reason: {_text(scope['reason'])}")
                print(f"Scope: run {_text(scope['task_id'])} / Subtask {_text(scope['subtask_id'])} / "
                      f"Agent {_text(scope['agent_id'])} / Attempt {scope['attempt']} / phase {_text(scope['phase'])} / one action only")
                print("Permission is valid once and limited to the approved URL.")
            if record["action_name"] == "run_python":
                binding=json.loads((record.get("action") or {}).get("runtime_binding", "{}"))
                print(f"Execution phase: {_text(binding.get('phase'))}, entry point: {_text(binding.get('entry'))}")
                print(f"Workspace: {_text(binding.get('workspace'))}")
                print(_table(["Mounted file", "Bytes", "SHA-256"], [[f["path"], f["size"], f["sha256"]] for f in binding.get("manifest", [])]))
                print(f"Writable outputs: {_text(binding.get('writable_outputs', []))}")
                print(f"Execution environment: {_text(json.dumps(binding.get('sandbox'), ensure_ascii=False))}")
                for path, preview in binding.get("code_previews", {}).items():
                    print(f"Code to run {_text(path)}: ")
                    print("\n".join(_text(line) for line in preview["content"].splitlines()))
                    if preview.get("truncated"):
                        print("(Preview truncated. Review the complete file and SHA-256.)")
        if record.get("response") is not None:
            print(f"Answer or decision: {_text(record['response'])}")
        if record.get("reason"):
            print(f"Reason: {_text(record['reason'])}")


def print_request_decision(run_id, record):
    print(f"Run ID: {_text(run_id)}")
    print(f"Request ID: {_text(record['id'])}")
    print(f"Request status: {_text(record['status'])}")
    if record.get("response") is not None:
        print(f"Answer or decision: {_text(record['response'])}")
    if record.get("reason"):
        print(f"Reason: {_text(record['reason'])}")
    print("Decision saved. Use resume to continue execution.")
    print(f"Check status before continuing: python -m src.cli.app status --run-id {_text(run_id)}")
    print(f"Resume from a safe checkpoint: python -m src.cli.app resume --run-id {_text(run_id)}")


def print_conversations(records):
    if not records:
        print("No accessible conversations.")
        return
    print(_table(["Conversation ID", "Type", "Members"], [
        [record["id"], record["kind"], ", ".join(record["member_ids"])] for record in records]))


def print_run_messages(records):
    if not records:
        print("No visible messages.")
        return
    for message in records:
        print(f"[{_text(message['created_at'])}] {_text(message['sender_id'])} → {_text(', '.join(message['recipient_ids']))}")
        print_chat_message("Message", message["content"])
        print()


def print_message_sent(message):
    print(f"Message delivered: {_text(message['id'])}")
    print("Agents receive this message during subsequent negotiation or execution.")



def print_research_event(event):
    if event["phase"] == "start":
        import json
        print(f"[Web {event['index']}/3] {_text(event['tool'])} "
              f"{_text(json.dumps(event['arguments'], ensure_ascii=False))}", flush=True)
    else:
        result = event["result"]
        print(f"[Web result] {'success' if result['success'] else 'failed'}, candidate sources: {event['source_count']}, "
              f"Elapsed: {format_seconds(result['elapsed'])}", flush=True)
        if result.get("error"):
            print(f"[Web error] {_text(result['error'])}", flush=True)
        if event.get("warning"):
            print(f"[Web notice] {_text(event['warning'])}", flush=True)
