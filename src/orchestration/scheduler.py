"""Validated dependency graph; execution handlers are runtime-owned."""
import json
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from src.orchestration.context import parallel_node
from src.orchestration.run_events import RunClock
from pathlib import PurePosixPath

from src.orchestration.artifacts import ARTIFACT_SUFFIXES, artifact_paths
from src.orchestration.models import SubTask, to_record
from src.orchestration.delegation_policy import DelegationPolicy
from src.orchestration.plan_validation import collect_validation_errors, raise_validation_errors


def parse_plan(response, task_id, registry, max_tasks=8, *, errors=None):
    """Parse the graph and optionally collect diagnostics for a planning retry."""
    raw = json.loads(response)
    diagnostics = [] if errors is None else errors
    if not isinstance(raw, dict) or "subtasks" not in raw or set(raw) - {
            "subtasks", "python_dependencies", "user_deliverables", "requirement_ledger", "deployment"}:
        diagnostics.append("计划顶层需要 subtasks，可额外声明 python_dependencies、user_deliverables 和 requirement_ledger；实际顶层字段：" + str(list(raw) if isinstance(raw, dict) else type(raw).__name__))
    rows = raw.get("subtasks") if isinstance(raw, dict) else None
    if isinstance(raw, dict) and "deployment" in raw:
        from src.application.deployment_contract import validate_deployment
        with collect_validation_errors(diagnostics):
            validate_deployment(raw["deployment"], [path for row in rows or []
                if isinstance(row, dict) for path in row.get("outputs", [])])
    if not isinstance(rows, list) or not 1 <= len(rows) <= max_tasks:
        if isinstance(raw, dict) and "subtasks" in raw:
            diagnostics.append("子任务数量超出预算")
        if errors is None:
            raise_validation_errors(diagnostics)
        return None
    unsupported = sorted({
        path for row in rows if isinstance(row, dict)
        for field in ("inputs", "outputs") if isinstance(row.get(field), list)
        for path in row[field] if isinstance(path, str)
        and PurePosixPath(path).suffix.lower() not in ARTIFACT_SUFFIXES
    })
    if unsupported:
        diagnostics.append(
            "Unsupported graph artifact paths: " + ", ".join(unsupported)
            + ". Remove these paths from every inputs/outputs array. "
              "Keep runtime file generation and checks in goals and acceptance criteria."
        )
    nodes, ids = [], set()
    required = {"id", "goal", "capability", "dependencies", "acceptance_criteria"}
    file_fields = {"inputs", "outputs"}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            diagnostics.append(f"子任务字段错误（第 {index} 项必须是对象）")
            continue
        label = row.get("id", f"#{index}")
        missing = sorted(required - row.keys())
        extra = sorted(row.keys() - required - file_fields)
        unpaired_files = bool(file_fields & row.keys()) and not file_fields <= row.keys()
        if missing or extra or unpaired_files:
            detail = f"子任务 {label} 字段错误：缺少={missing}；多余={extra}"
            if unpaired_files:
                detail += "；inputs 和 outputs 必须同时提供"
            diagnostics.append(detail)
        before = len(diagnostics)
        for key in ("id", "goal", "capability"):
            if key in row and (not isinstance(row[key], str) or not row[key].strip()):
                diagnostics.append(f"子任务 {label} 的 {key} 必须是非空字符串")
        for key in ("dependencies", "acceptance_criteria", *sorted(file_fields & row.keys())):
            if key in row and (not isinstance(row[key], list)
                               or not all(isinstance(x, str) and x.strip() for x in row[key])):
                diagnostics.append(f"子任务 {label} 的 {key} 必须为字符串数组")
        if row.get("acceptance_criteria") == []:
            diagnostics.append(f"子任务 {label} 的验收条件不能为空")
        identity = row.get("id")
        if isinstance(identity, str) and identity:
            if identity in ids:
                diagnostics.append(f"子任务ID重复：{identity}")
            ids.add(identity)
        capability = row.get("capability")
        matches = registry.find(capability) if isinstance(capability, str) and capability.strip() else ()
        if isinstance(capability, str) and capability.strip() and not matches:
            diagnostics.append(f"子任务 {label} 不存在具备所需能力的Agent：{capability}")
        paths = {}
        for field in ("inputs", "outputs"):
            values = row.get(field, [])
            if isinstance(values, list) and all(isinstance(value, str) and value.strip() for value in values):
                with collect_validation_errors(diagnostics):
                    paths[field] = artifact_paths(values)
        if missing or unpaired_files or len(diagnostics) != before:
            continue
        nodes.append(SubTask(task_id, row["goal"], tuple(row["acceptance_criteria"]),
            id=identity, dependencies=tuple(row["dependencies"]),
            assigned_agent_id=next((agent.id for agent in matches if agent.id == capability), matches[0].id),
            max_attempts=1,
            input_files=paths["inputs"], output_files=paths["outputs"]))
    valid_graph = len(nodes) == len(rows)
    for node in nodes:
        if len(set(node.dependencies)) != len(node.dependencies) or any(d not in ids or d == node.id for d in node.dependencies):
            diagnostics.append(f"子任务 {node.id} 的依赖缺失、重复或引用自身")
            valid_graph = False
    if valid_graph:
        done = set()
        while len(done) < len(nodes):
            ready = [n.id for n in nodes if n.id not in done and set(n.dependencies) <= done]
            if not ready:
                diagnostics.append("任务图存在循环依赖")
                valid_graph = False
                break
            done.update(ready)
    if errors is None:
        raise_validation_errors(diagnostics)
    return nodes if valid_graph else None


class GraphScheduler:
    def __init__(self, registry, handlers, max_tasks=8, negotiator=None,
                 max_delegation_depth=2, max_delegations_per_task=2,
                 delegation_policy=None, max_revisions=1, max_workers=1,
                 parallel_eligible=None, skip_negotiation=False):
        for value in (max_tasks, max_delegation_depth, max_delegations_per_task):
            if type(value) is not int or value < 0:
                raise ValueError("调度预算必须为非负整数")
        self.registry, self.handlers, self.max_tasks = registry, handlers, max_tasks
        self.negotiator = negotiator
        self.max_depth = max_delegation_depth
        self.max_children = max_delegations_per_task
        self.delegation_policy = delegation_policy if delegation_policy is not None else DelegationPolicy()
        if type(max_revisions) is not int or not 0 <= max_revisions <= 3:
            raise ValueError("max_revisions必须为0至3")
        self.max_revisions = max_revisions
        if type(max_workers) is not int or not 1 <= max_workers <= 4:
            raise ValueError("并行数必须为1至4")
        self.max_workers = max_workers
        self.parallel_eligible = parallel_eligible or (lambda node: False)
        self.skip_negotiation = skip_negotiation

    def run(self, response, task_id, checkpoint_store=None, resume=False, metadata=None, run_clock=None, defer_finish=False, checkpoint_extra=None):
        nodes = parse_plan(response, task_id, self.registry, self.max_tasks)
        # Validate all bindings before executing any side effects.
        if any(n.assigned_agent_id not in self.handlers for n in nodes):
            raise ValueError("Agent没有执行处理器")
        results, events = {}, []
        continuations = {}
        by_id = {n.id: n for n in nodes}
        children = {}
        history, revision_feedback = [], {}
        revisions = 0
        defect_ledger = {}
        for node in nodes:
            node.max_attempts = 1 + self.max_revisions
        if resume:
            from src.orchestration.checkpoints import RecoveryRequired
            saved = checkpoint_store.load()
            if saved["phase"] != "safe":
                raise RecoveryRequired("上次退出发生在执行或委派处理中，需要核查，禁止自动重复执行：" + saved["phase"])
            if saved["task_id"] != task_id or saved["plan"] != response:
                raise ValueError("检查点与任务不匹配")
            nodes = [SubTask(**{**r, "dependencies": tuple(r["dependencies"]),
                     "acceptance_criteria": tuple(r["acceptance_criteria"]),
                     "input_files": tuple(r.get("input_files", ())),
                     "output_files": tuple(r.get("output_files", ()))}) for r in saved["nodes"]]
            by_id = {n.id: n for n in nodes}
            results, events, children = saved["results"], saved["events"], saved["children"]
            continuations = saved.get("continuations", {})
            history, revision_feedback, revisions = saved["history"], saved["feedback"], saved["revisions"]
            defect_ledger = saved.get("defect_ledger", {})
            if self.negotiator is not None and saved["negotiation"] is not None:
                self.negotiator.restore(saved["negotiation"])
            for node in nodes:
                if node.status == "READY":
                    node.status = "PENDING"

        clock = run_clock or RunClock(task_id, saved if resume else None)
        if resume:
            clock.emit("run.resumed")
            clock.resolve(checkpoint_store)
        active = []
        parallel_active = set()
        def save(phase="safe"):
            if checkpoint_store is None:
                return
            unknown = next((n.id for n in nodes if n.status == "UNKNOWN"), None)
            if unknown is not None:
                phase = "unknown:" + unknown
            if len(active) > 1:
                phase = "delegation"
            if parallel_active and unknown is None:
                phase = "parallel:" + ",".join(sorted(parallel_active))
            checkpoint_store.save({"task_id": task_id, "plan": response, "phase": phase,
                "metadata": metadata or {}, "nodes": [to_record(n) for n in nodes],
                "results": results, "events": events, "children": children,
                "history": history, "feedback": revision_feedback, "revisions": revisions,
                "continuations": continuations, "defect_ledger": defect_ledger, **clock.snapshot(),
                **(checkpoint_extra() if checkpoint_extra else {}),
                "negotiation": self.negotiator.snapshot() if self.negotiator else None})
        if self.negotiator is not None:
            self.negotiator.checkpoint = save

        def emit(node, status, **extra):
            node.status = status
            events.append({"subtask_id": node.id, "status": status, **extra})

        def delegate(parent, arguments):
            # The actor and parent identity originate from the active negotiation frame.
            sender = self.registry.get(parent.assigned_agent_id)
            candidates = [p for p in self.registry.find(arguments["capability"])
                          if p.id in self.handlers and self.delegation_policy.allows(
                              sender, p, arguments["capability"])]
            if not candidates:
                events.append({"subtask_id": parent.id, "event_type": "delegation.denied", "status": parent.status,
                    "actor_id": sender.id, "capability": arguments["capability"],
                    "reason": "没有满足委派授权策略的接收Agent"})
                return {"success": False, "error": "委派权限不足或没有获准接收Agent"}
            if len(nodes) >= self.max_tasks:
                return {"success": False, "error": "总子任务数量预算耗尽"}
            if parent.delegation_depth >= self.max_depth:
                return {"success": False, "error": "委派深度预算耗尽"}
            if len(children.get(parent.id, [])) >= self.max_children:
                return {"success": False, "error": "父任务委派次数预算耗尽"}
            child = SubTask(task_id, arguments["goal"], tuple(arguments["acceptance_criteria"]),
                assigned_agent_id=candidates[0].id, parent_subtask_id=parent.id,
                dependencies=parent.dependencies, delegation_depth=parent.delegation_depth + 1,
                max_attempts=1 + self.max_revisions)
            nodes.append(child)
            events.append({"subtask_id": parent.id, "event_type": "delegation.authorized", "status": parent.status,
                "actor_id": sender.id, "recipient_id": child.assigned_agent_id,
                "capability": arguments["capability"], "child_id": child.id})
            by_id[child.id] = child
            children.setdefault(parent.id, []).append(child.id)
            emit(parent, "WAITING_DEPENDENCY", child_id=child.id)
            execute(child)
            emit(parent, "READY", resumed_from=child.id)
            return {"subtask_id": child.id, "status": child.status, **results[child.id]}

        def complete(node, result):
            if not isinstance(result, dict) or type(result.get("success")) is not bool:
                result = {"success": False, "error": "执行结果必须包含布尔success"}
            if result.get("status") in {"WAITING_APPROVAL", "WAITING_HUMAN", "UNKNOWN"}:
                if not isinstance(result.get("continuation"), dict):
                    result = {"success": False, "error": "缺少安全续执行状态"}
                else:
                    if result["status"] in {"WAITING_HUMAN", "WAITING_APPROVAL"}:
                        clock.requested(node, result)
                    continuations[node.id] = result["continuation"]
                    results[node.id] = {key: value for key, value in result.items() if key != "continuation"}
                    emit(node, result["status"])
                    return
            if children.get(node.id):
                result = {**result, "delegated_results": {c: results[c] for c in children[node.id]}}
            from src.orchestration.defect_ledger import update as update_defects
            update_defects(defect_ledger, node.id, result, node.attempt_count)
            if (metadata or {}).get("track_defects") and result["success"] and any(
                    item["reporter"] == node.id and item["status"] != "RESOLVED" for item in defect_ledger.values()):
                result = {**result, "success":False, "error":"Previously reported defects lack matching runtime tests or independent document re-review evidence."}
            results[node.id] = result
            if node.attempt_count and not any(e["event_type"] == "subtask.attempt.finished" and e["subtask_id"] == node.id and e["data"]["attempt"] == node.attempt_count for e in clock.events):
                clock.emit("subtask.attempt.finished", node, {"attempt": node.attempt_count, "status": "SUCCEEDED" if result["success"] else "FAILED"})
            continuations.pop(node.id, None)
            emit(node, "SUCCEEDED" if result["success"] else "FAILED")

        def execute(node, continuing=False, defer_handler=False):
            active.append(node.id)
            if not continuing:
                emit(node, "READY")
            try:
                if not continuing and node.attempt_count >= node.max_attempts:
                    raise ValueError("节点执行次数预算耗尽")
                if not continuing:
                    for child_id in tuple(children.get(node.id, [])):
                        if by_id[child_id].status == "PENDING":
                            execute(by_id[child_id])
                decision = ({"accepted": True} if continuing or self.skip_negotiation else
                    self.negotiator(node, {d: results[d] for d in node.dependencies}) if self.negotiator else {"accepted": True})
                if not isinstance(decision, dict) or type(decision.get("accepted")) is not bool:
                    raise ValueError("协商结果格式错误")
                if self.skip_negotiation and not continuing:
                    events.append({"subtask_id": node.id, "event_type": "negotiation.skipped", "reason": "runtime_short_plan"})
                if not decision["accepted"]:
                    result = {"success": False, "error": decision.get("error", "任务被拒绝")}
                else:
                    emit(node, "RUNNING", agent_id=node.assigned_agent_id)
                    if not continuing:
                        node.attempt_count += 1
                        clock.emit("subtask.attempt.started", node, {"attempt": node.attempt_count})
                    inputs = {d: results[d] for d in node.dependencies}
                    inputs.update({c: results[c] for c in children.get(node.id, [])})
                    if (metadata or {}).get('track_defects'):
                        pending_defects=[item for item in defect_ledger.values()
                            if item['reporter']==node.id and item['status']!='RESOLVED']
                        if pending_defects:inputs['__unresolved_defects__']=deepcopy(pending_defects)
                    if node.id in revision_feedback:
                        inputs["__revision__"] = revision_feedback[node.id]
                        previous = next(
                            (item["result"] for item in reversed(history)
                             if item["subtask_id"] == node.id and item["revision"] == revision_feedback[node.id]["revision"]),
                            None,
                        )
                        if previous and previous.get("web_evidence"):
                            inputs["__previous_web_evidence__"] = previous["web_evidence"]
                        if previous and (previous.get("artifacts") or previous.get("revision_drafts")):
                            inputs["__revision_files__"] = previous.get("artifacts") or previous["revision_drafts"]
                            if not any(event.get("action") in {"git_commit", "git_push"}
                                       and event.get("status") == "SUCCEEDED"
                                       for event in previous.get("execution", {}).get("events", [])):
                                inputs["__unpublished_revision__"] = True
                    if continuing:
                        inputs["__continuation__"] = continuations[node.id]
                    save("handler:" + node.id)
                    if defer_handler and not children.get(node.id):
                        active.pop()
                        return node, deepcopy(inputs)
                    result = self.handlers[node.assigned_agent_id](node, inputs)
                    if not isinstance(result, dict) or type(result.get("success")) is not bool:
                        raise ValueError("执行结果必须包含布尔success")
                    if result.get("status") in {"WAITING_APPROVAL", "WAITING_HUMAN", "UNKNOWN"}:
                        if len(active) > 1 or not isinstance(result.get("continuation"), dict):
                            raise ValueError("缺少安全续执行状态或处于嵌套委派")
                        if result["status"] in {"WAITING_HUMAN", "WAITING_APPROVAL"}:
                            clock.requested(node, result)
                        continuations[node.id] = result["continuation"]
                        results[node.id] = {key: value for key, value in result.items() if key != "continuation"}
                        emit(node, result["status"])
                        active.pop()
                        save()
                        return
            except Exception as exc:
                result = {"success": False, "error": str(exc) or type(exc).__name__}
            complete(node, result)
            active.pop()

        def revise(node):
            nonlocal revisions
            result = results.get(node.id, {})
            role = self.registry.get(node.assigned_agent_id).role
            review = (result.get("local_verification") or {}) if role == "coder" else result
            if (role not in {"coder", "verifier"} or node.status != "FAILED"
                    or review.get("success") is not False
                    or review.get("revision_required") is not True):
                return
            # Find upstream Coder nodes; model-provided IDs cannot select arbitrary tasks.
            defects = review.get("defects", [])
            if role == "coder":
                upstream = set()
                pending = list(node.dependencies)
                while pending:
                    identity = pending.pop()
                    if identity not in upstream:
                        upstream.add(identity)
                        pending.extend(by_id[identity].dependencies)
                targets = {
                    identity for identity in upstream
                    if self.registry.get(by_id[identity].assigned_agent_id).role == "coder"
                    and any(path in node.input_files and path in by_id[identity].output_files
                            for defect in defects for path in defect["files"])
                }
                if result.get("execution", {}).get("defect_report"):
                    failed_files = {path for defect in defects for path in defect["files"]}
                    if not failed_files or any(
                        sum(path in by_id[i].output_files for i in targets) != 1
                        for path in failed_files
                    ):
                        events.append({"subtask_id": node.id, "status": "FAILED",
                                       "event_type": "defect.unroutable"})
                        return
                # A test-producing Coder may expose a defect in code owned by
                # its prerequisite. A failed runtime assertion is evidence of
                # that defect even when the reviewer omitted structured file
                # ownership. Rework the producer, then invalidate this test
                # node and all downstream consumers together.
                if not targets and any(path.startswith('test_') or '/test_' in path
                                       for path in node.output_files):
                    targets = {identity for identity in upstream
                               if self.registry.get(by_id[identity].assigned_agent_id).role == 'coder'
                               and any(path in node.input_files and path in by_id[identity].output_files
                                       and path.endswith('.py') and not path.startswith('test_')
                                       for path in by_id[identity].output_files)}
                targets = targets or {node.id}
            else:
                upstream = set()
                pending = list(node.dependencies)
                while pending:
                    identity = pending.pop()
                    if identity not in upstream:
                        upstream.add(identity)
                        pending.extend(by_id[identity].dependencies)
                        pending.extend(children.get(identity, []))
                targets = {identity for identity in upstream
                           if self.registry.get(by_id[identity].assigned_agent_id).role == "coder"}
                if defects and all(item["files"] for item in defects):
                    failed_files = {path for item in defects for path in item["files"]}
                    owners = {path: identity for identity in targets for path in by_id[identity].output_files}
                    if failed_files <= owners.keys():
                        targets = {owners[path] for path in failed_files}
            if not targets:
                return
            # A bounded report-only correction can use verified evidence even
            # if earlier evidence gathering used the default shared budget.
            report_correction = (
                revisions == self.max_revisions
                and (metadata or {}).get("allow_report_correction") is True
                and bool(defects)
                and all(defect["files"] for defect in defects)
                and all("sources.md" in by_id[identity].input_files
                        and "sources.md" not in by_id[identity].output_files
                        and all(PurePosixPath(path).suffix.lower() in {".html", ".md", ".txt"}
                                for path in by_id[identity].output_files)
                        for identity in targets)
                and {path for defect in defects for path in defect["files"]}
                    <= {path for identity in targets for path in by_id[identity].output_files}
            )
            if revisions >= self.max_revisions and not report_correction:
                events.append({"subtask_id": node.id, "status": "FAILED",
                    "event_type": "revision.exhausted"})
                return
            affected = set(targets)
            changed = True
            while changed:
                changed = False
                for item in nodes:
                    # A delegated child is part of its parent's execution generation.
                    if (set(item.dependencies) & affected or item.parent_subtask_id in affected
                            or set(children.get(item.id, [])) & affected):
                        if item.id not in affected:
                            affected.add(item.id)
                            changed = True
            exhausted = [by_id[i] for i in affected if by_id[i].attempt_count >= by_id[i].max_attempts]
            if exhausted:
                if not report_correction or any(
                        item.id not in targets and self.registry.get(item.assigned_agent_id).role != "verifier"
                        for item in exhausted):
                    events.append({"subtask_id": node.id, "status": "FAILED",
                        "event_type": "revision.exhausted"})
                    return
                for item in exhausted:
                    item.max_attempts = item.attempt_count + 1
            revisions += 1
            for defect in defect_ledger.values():
                owners = [identity for identity in targets if set(defect['files']) & set(by_id[identity].output_files)]
                if owners and defect['status'] != 'RESOLVED':
                    defect.update(status='AWAITING_RETEST',owners=sorted(owners),revision=revisions)
            clock.emit("revision.started", data={"revision_no": revisions, "affected_subtask_ids": sorted(affected),
                                                      **({"scope": "report_only"} if report_correction else {})})
            feedback = review.get("feedback") or review.get("error") or "验收失败，请修改后重新执行"
            for item in nodes:
                if item.id not in affected:
                    continue
                continuations.pop(item.id, None)
                history.append({"subtask_id": item.id, "attempt": item.attempt_count,
                    "revision": revisions, "status": item.status,
                    "result": deepcopy(results.pop(item.id, None)),
                    **({"revision_feedback": feedback} if item.id in targets else {})})
                revision_feedback[item.id] = {"revision": revisions, "feedback": feedback,
                                              "verifier_id": node.id}
                if defects:
                    revision_feedback[item.id]["defects"] = deepcopy(defects)
                emit(item, "NEEDS_REVISION", event_type="result.invalidated", revision=revisions)
                if self.negotiator is not None:
                    self.negotiator.prepare_revision(item, feedback)
                emit(item, "PENDING", revision=revisions)

        if self.negotiator is not None:
            if self.negotiator.delegate_callback is not None:
                raise ValueError("协商器已绑定其他调度器")
            self.negotiator.delegate_callback = delegate
        save()
        paused_states = {"WAITING_APPROVAL", "WAITING_HUMAN", "UNKNOWN"}
        if resume:
            for node in nodes:
                if node.status in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
                    if node.id not in continuations:
                        raise ValueError("等待节点缺少续执行检查点")
                    execute(node, continuing=True)
                    revise(node)
                    save()
                    if node.status in paused_states:
                        break
        def compatible(batch, candidate):
            if (not self.parallel_eligible(candidate) or candidate.parent_subtask_id
                    or children.get(candidate.id)):
                return False
            candidate_paths = {p.lower() for p in candidate.output_files}
            for other in batch:
                if candidate.id in other.dependencies or other.id in candidate.dependencies:
                    return False
                for left in candidate_paths:
                    for right in (p.lower() for p in other.output_files):
                        if left == right or left.startswith(right + "/") or right.startswith(left + "/"):
                            return False
            return True

        def run_parallel(batch):
            jobs = []
            # Negotiation and all graph mutation happen on the scheduler thread.
            for node in batch:
                job = execute(node, defer_handler=True)
                if job:
                    jobs.append(job)
                    parallel_active.add(node.id)
                save()
            if not jobs:
                return
            events.append({"event_type": "execution.parallel_batch", "subtask_ids": [node.id for node, _ in jobs],
                           "max_workers": self.max_workers})
            save()
            def invoke(node, inputs):
                token = parallel_node.set(node.id)
                try:
                    return self.handlers[node.assigned_agent_id](node, inputs)
                finally:
                    parallel_node.reset(token)
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="agentlab") as pool:
                futures = {pool.submit(copy_context().run, invoke, node, inputs): node
                           for node, inputs in jobs}
                for future in as_completed(futures):
                    node = futures[future]
                    try:
                        result = future.result()
                    except Exception as exc:
                        result = {"success": False, "error": str(exc) or type(exc).__name__}
                    complete(node, result)
                    parallel_active.remove(node.id)
                    save()
            # Rework cannot invalidate a sibling while it is still executing.
            for node, _ in jobs:
                revise(node)
            save()

        conversation_paused=False
        while any(n.status == "PENDING" for n in nodes) and not any(n.status in paused_states for n in nodes):
            from src.application.conversation_service import boundary_pause
            pause_ids=boundary_pause(task_id)
            if pause_ids:
                clock.paused(pause_ids)
                events.append({'status':'WAITING_HUMAN','reason':'conversation_pause','message_ids':pause_ids})
                conversation_paused=True
                save()
                break
            for node in nodes:
                if node.status == "PENDING" and any(by_id[d].status in {"FAILED", "CANCELLED"} for d in node.dependencies):
                    node.status = "CANCELLED"
                    events.append({"subtask_id": node.id, "status": node.status, "reason": "依赖失败"})
                    save()
            ready = [node for node in nodes if node.status == "PENDING"
                     and all(by_id[d].status == "SUCCEEDED" for d in node.dependencies)]
            if not ready:
                continue
            batch = []
            for node in ready:
                if len(batch) < self.max_workers and compatible(batch, node):
                    batch.append(node)
            if len(batch) > 1:
                run_parallel(batch)
            else:
                execute(ready[0])
                revise(ready[0])
                save()
        if self.negotiator is not None:
            self.negotiator.delegate_callback = None
        waiting = "WAITING_HUMAN" if conversation_paused else next((n.status for n in nodes if n.status in paused_states), None)
        final_status = waiting or ("SUCCEEDED" if all(n.status == "SUCCEEDED" for n in nodes) else "FAILED")
        if not defer_finish and not waiting:
            clock.finish(final_status)
        save()
        return {**clock.snapshot(), "task_id": task_id, "status": waiting or ("SUCCEEDED" if all(n.status == "SUCCEEDED" for n in nodes) else "FAILED"),
                "subtasks": [to_record(n) for n in nodes], "results": results, "events": events,
                "revision_count": revisions, "invalidated_results": history, "defect_ledger": defect_ledger}
