"""Validated dependency graph; execution handlers are runtime-owned."""
import json
from src.orchestration.models import SubTask, to_record


def parse_plan(response, task_id, registry, max_tasks=8):
    raw = json.loads(response)
    if not isinstance(raw, dict) or set(raw) != {"subtasks"}:
        raise ValueError("计划必须只包含subtasks")
    rows = raw["subtasks"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= max_tasks:
        raise ValueError("子任务数量超出预算")
    nodes, capabilities = [], {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "goal", "capability", "dependencies", "acceptance_criteria"}:
            raise ValueError("子任务字段错误")
        for key in ("id", "goal", "capability"):
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError("子任务标识、目标和能力必须非空")
        for key in ("dependencies", "acceptance_criteria"):
            if not isinstance(row[key], list) or not all(isinstance(x, str) and x.strip() for x in row[key]):
                raise ValueError("依赖和验收条件必须为字符串数组")
        if not row["acceptance_criteria"]:
            raise ValueError("验收条件不能为空")
        if row["id"] in capabilities:
            raise ValueError("子任务ID重复")
        matches = registry.find(row["capability"])
        if not matches:
            raise ValueError("不存在具备所需能力的Agent")
        capabilities[row["id"]] = row["capability"]
        nodes.append(SubTask(task_id, row["goal"], tuple(row["acceptance_criteria"]),
            id=row["id"], dependencies=tuple(row["dependencies"]),
            assigned_agent_id=matches[0].id, max_attempts=1))
    ids = set(capabilities)
    for node in nodes:
        if len(set(node.dependencies)) != len(node.dependencies) or any(d not in ids or d == node.id for d in node.dependencies):
            raise ValueError("依赖缺失、重复或引用自身")
    done = set()
    while len(done) < len(nodes):
        ready = [n.id for n in nodes if n.id not in done and set(n.dependencies) <= done]
        if not ready:
            raise ValueError("任务图存在循环依赖")
        done.update(ready)
    return nodes


class GraphScheduler:
    def __init__(self, registry, handlers, max_tasks=8, negotiator=None):
        self.registry, self.handlers, self.max_tasks = registry, handlers, max_tasks
        self.negotiator = negotiator

    def run(self, response, task_id):
        nodes = parse_plan(response, task_id, self.registry, self.max_tasks)
        # Validate all bindings before executing any side effects.
        if any(n.assigned_agent_id not in self.handlers for n in nodes):
            raise ValueError("Agent没有执行处理器")
        results, events = {}, []
        by_id = {n.id: n for n in nodes}
        while any(n.status == "PENDING" for n in nodes):
            for node in nodes:
                if node.status != "PENDING":
                    continue
                if any(by_id[d].status in {"FAILED", "CANCELLED"} for d in node.dependencies):
                    node.status = "CANCELLED"
                    events.append({"subtask_id": node.id, "status": node.status, "reason": "依赖失败"})
                elif all(by_id[d].status == "SUCCEEDED" for d in node.dependencies):
                    node.status = "READY"
                    events.append({"subtask_id": node.id, "status": "READY"})
                    try:
                        decision = self.negotiator(node, {d: results[d] for d in node.dependencies}) if self.negotiator else {"accepted": True}
                        if not isinstance(decision, dict) or type(decision.get("accepted")) is not bool:
                            raise ValueError("协商结果格式错误")
                        if not decision["accepted"]:
                            results[node.id] = {"success": False, "error": decision.get("error", "任务被拒绝")}
                            node.status = "FAILED"
                            events.append({"subtask_id": node.id, "status": "FAILED", "reason": results[node.id]["error"]})
                            continue
                        node.status, node.attempt_count = "RUNNING", 1
                        events.append({"subtask_id": node.id, "status": "RUNNING", "agent_id": node.assigned_agent_id})
                        result = self.handlers[node.assigned_agent_id](node, {d: results[d] for d in node.dependencies})
                        if not isinstance(result, dict) or type(result.get("success")) is not bool:
                            raise ValueError("执行结果必须包含布尔success")
                    except Exception as exc:
                        # Keep independent branches runnable after a handler crash.
                        result = {"success": False, "error": type(exc).__name__}
                    results[node.id] = result
                    node.status = "SUCCEEDED" if result["success"] else "FAILED"
                    events.append({"subtask_id": node.id, "status": node.status})
        return {"task_id": task_id, "status": "SUCCEEDED" if all(n.status == "SUCCEEDED" for n in nodes) else "FAILED",
                "subtasks": [to_record(n) for n in nodes], "results": results, "events": events}
