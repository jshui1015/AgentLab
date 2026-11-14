"""Plain terminal presentation; no model calls or persistence."""
import sys
import unicodedata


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
    return "N/A" if value is None else f"{value:.2f} 秒"


def format_rate(value):
    return "N/A" if value is None else f"{value:.2%}"


def show_error(message):
    print(f"错误：{_text(message)}", file=sys.stderr)


def show_run_result(result):
    print(f"运行 ID：{_text(result['run_id'])}")
    print(f"总任务状态：{_text(result['status'])}")
    print(f"输出目录：{_text(result['workspace'])}")
    if result.get("error"):
        show_error(result["error"])
    if result["status"] in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
        print(f"查看人工请求：python -m src.cli.app requests --run-id {result['run_id']}")
    print(f"查看状态：python -m src.cli.app status --run-id {result['run_id']}")


def print_status(snapshot):
    print(f"运行 ID：{_text(snapshot['run_id'])}")
    print(f"总任务状态：{_text(snapshot['status'])}")
    print(f"检查点阶段：{_text(snapshot['checkpoint_phase'])}")
    print(f"允许恢复（安全边界）：{'是' if snapshot['can_resume'] else '否'}")
    print(f"输出目录：{_text(snapshot['workspace'])}")
    print("状态为最后持久化快照，不代表进程仍在运行。")
    nodes = snapshot["subtasks"]
    if nodes:
        print(_table(["子任务 ID", "角色", "状态", "执行次数", "输入", "输出"], [
            [n["id"], n.get("assigned_agent_id"), n["status"], n.get("attempt_count", 0),
             _paths(n.get("input_files", [])), _paths(n.get("output_files", []))] for n in nodes]))
    else:
        print("暂无子任务记录。")
    if snapshot["requires_review"]:
        print(f"需要人工核查：{_text(snapshot['checkpoint_phase'])}；禁止自动重放。")
    if snapshot["checkpoint_phase"] is None:
        print("缺少可用检查点，不能恢复；当前状态来自图报告。")
    if snapshot.get("error"):
        print(f"当前错误：{_text(snapshot['error'])}")
    for node_id, error in snapshot.get("node_errors", {}).items():
        print(f"子任务 {_text(node_id)} 错误：{_text(error)}")


def print_metrics(metrics):
    counts = metrics["node_status_counts"]
    total = metrics["node_count"]
    succeeded = metrics["succeeded_node_count"]
    waiting = sum(count for state, count in counts.items() if state.startswith("WAITING_"))
    rate = format_rate(metrics["completion_rate"])
    if metrics["completion_rate"] is not None:
        rate += f" ({succeeded}/{metrics['terminal_node_count']})"
    print(f"运行 ID：{_text(metrics['run_id'])}")
    print(_table(["指标", "值"], [
        ["总任务状态", metrics["status"]],
        ["节点总数", total],
        ["终态节点数", metrics["terminal_node_count"]],
        ["成功节点", succeeded],
        ["失败节点", counts.get("FAILED", 0)],
        ["取消节点", counts.get("CANCELLED", 0)],
        ["等待节点", waiting],
        ["等待审批", counts.get("WAITING_APPROVAL", 0)],
        ["等待人工", counts.get("WAITING_HUMAN", 0)],
        ["子任务完成率", rate],
        ["累计执行次数", metrics["execution_count"]],
        ["返工次数", metrics["revision_count"]],
        ["当前单次进程耗时", format_seconds(metrics["process_elapsed_seconds"])],
        ["跨恢复总耗时（含等待）", format_seconds(metrics.get("total_elapsed_seconds"))],
        ["累计活跃执行耗时", format_seconds(metrics.get("active_elapsed_seconds"))],
        ["人工等待耗时", format_seconds(metrics.get("human_wait_elapsed_seconds"))],
    ]))
    print("完成率 = 成功节点 / 终态节点（成功、失败、取消）；等待和其他非终态节点不计入分母。")


def print_chat_message(speaker, content):
    text = "".join(c if c in "\n\t" or not unicodedata.category(c).startswith("C") else " "
                   for c in content)
    print(f"{speaker}：{text}")


def print_human_requests(run_id, requests):
    print(f"运行 ID：{_text(run_id)}")
    if not requests:
        print("没有匹配的人工请求（可能尚未接入审批后端或没有待处理请求）。")
        return
    print(_table(["请求 ID", "类型", "子任务", "Agent", "轮次", "状态"], [
        [r["id"], r["kind"], r.get("subtask_id"), r["requesting_agent_id"], r["attempt"], r["status"]]
        for r in requests]))
    for record in requests:
        print(f"\n请求 {_text(record['id'])}：{_text(record['question'])}")
        if record.get("action_name"):
            import json
            print(f"动作：{_text(record['action_name'])}")
            arguments = record.get("action") or {}
            hidden = {"permission_binding"} | ({"runtime_binding"} if record["action_name"] == "run_python" else set())
            displayed = {k: v for k, v in arguments.items() if k not in hidden}
            print(f"参数：{_text(json.dumps(displayed, ensure_ascii=False, sort_keys=True))}")
            print(f"目标：{_text(record.get('target'))}")
            if arguments.get("permission_binding"):
                scope = json.loads(arguments["permission_binding"])
                print(f"单次权限：{_text(scope['tool'])}；批准目标：{_text(scope['target'])}")
                print(f"申请原因：{_text(scope['reason'])}")
                print(f"有效范围：任务 {_text(scope['task_id'])} / 子任务 {_text(scope['subtask_id'])} / "
                      f"Agent {_text(scope['agent_id'])} / 轮次 {scope['attempt']} / 阶段 {_text(scope['phase'])} / 仅当前动作一次")
                print("不授予长期权限；重定向不能超出批准的具体 URL。")
            if record["action_name"] == "run_python":
                binding=json.loads((record.get("action") or {}).get("runtime_binding", "{}"))
                print(f"执行阶段：{_text(binding.get('phase'))}；入口：{_text(binding.get('entry'))}")
                print(f"工作区：{_text(binding.get('workspace'))}")
                print(_table(["挂载文件", "字节数", "SHA-256"], [[f["path"], f["size"], f["sha256"]] for f in binding.get("manifest", [])]))
                print(f"可写输出：{_text(binding.get('writable_outputs', []))}")
                print(f"执行环境：{_text(json.dumps(binding.get('sandbox'), ensure_ascii=False))}")
                for path, preview in binding.get("code_previews", {}).items():
                    print(f"待执行代码 {_text(path)}：")
                    print("\n".join(_text(line) for line in preview["content"].splitlines()))
                    if preview.get("truncated"):
                        print("（预览已截断，请结合完整文件和SHA-256审查）")
        if record.get("response") is not None:
            print(f"回复/决定：{_text(record['response'])}")
        if record.get("reason"):
            print(f"原因：{_text(record['reason'])}")


def print_request_decision(run_id, record):
    print(f"运行 ID：{_text(run_id)}")
    print(f"请求 ID：{_text(record['id'])}")
    print(f"请求状态：{_text(record['status'])}")
    if record.get("response") is not None:
        print(f"回复/决定：{_text(record['response'])}")
    if record.get("reason"):
        print(f"原因：{_text(record['reason'])}")
    print("决定已保存，本命令未执行工具，也未自动恢复任务。")
    print(f"继续前先检查状态：python -m src.cli.app status --run-id {_text(run_id)}")
    print(f"从支持的安全边界恢复：python -m src.cli.app resume --run-id {_text(run_id)}")


def print_conversations(records):
    if not records:
        print("当前没有可访问的会话")
        return
    print(_table(["会话 ID", "类型", "成员"], [
        [record["id"], record["kind"], ", ".join(record["member_ids"])] for record in records]))


def print_run_messages(records):
    if not records:
        print("当前没有可见消息")
        return
    for message in records:
        print(f"[{_text(message['created_at'])}] {_text(message['sender_id'])} → {_text(', '.join(message['recipient_ids']))}")
        print_chat_message("正文", message["content"])
        print()


def print_message_sent(message):
    print(f"消息已保存并投递：{_text(message['id'])}")
    print("消息不会自动启动 Agent 或重跑已完成节点；后续协商或执行时读取。")



def print_research_event(event):
    if event["phase"] == "start":
        import json
        print(f"[联网 {event['index']}/3] {_text(event['tool'])} "
              f"{_text(json.dumps(event['arguments'], ensure_ascii=False))}", flush=True)
    else:
        result = event["result"]
        print(f"[联网结果] {'成功' if result['success'] else '失败'}；候选来源数：{event['source_count']}；"
              f"耗时：{format_seconds(result['elapsed'])}", flush=True)
        if result.get("error"):
            print(f"[联网错误] {_text(result['error'])}", flush=True)
        if event.get("warning"):
            print(f"[联网提示] {_text(event['warning'])}", flush=True)
