"""Launch a Graph run from a durable message in an existing group."""
import json
import re
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

from src.application import assistant, chat, inputs, messaging, research, runs
from src.orchestration.models import Message, to_record
from src.orchestration.planning import preserve_analysis_dependency

_REPORTABLE = {"WAITING_HUMAN", "WAITING_APPROVAL", "UNKNOWN", "SUCCEEDED", "FAILED", "CANCELLED"}


def _group(router, actor, conversation_id):
    group = next((item for item in router.conversations(actor) if item.id == conversation_id), None)
    if group is None or group.kind != "group":
        raise ValueError("Task launch requires membership in a group conversation")
    agents = tuple(member for member in group.member_ids if not member.startswith("human:"))
    if len(agents) < 2:
        raise ValueError("Task launch requires at least two agents")
    return group


def _publication_outputs(goal, roles):
    """Recognize cross-channel newsroom publication requests before model planning."""
    if not roles or not {"chief_editor", "reporter", "fact_checker", "editor"} <= roles.keys():
        return ()
    article = re.search(r"\b(?:news report|news article|news story)\b|新闻稿|新闻报道", goal, re.I)
    channels = re.search(r"\b(?:across|for)\s+(?:different|multiple|several)\s+channels\b|多渠道", goal, re.I)
    return ("news_report.md", "channel_pack.txt", "sources.md") if article and channels else ()


def _previous_delivery(origin):
    previous_id = origin["previous_run_id"]
    previous = runs.read_run_checkpoint(previous_id)
    link = previous["metadata"].get("group_origin", {})
    if (link.get("source_run_id"), link.get("conversation_id")) != (
            origin["source_run_id"], origin["conversation_id"]):
        raise ValueError("Previous run belongs to a different group")
    if runs.get_run_status(previous_id)["status"] != "SUCCEEDED":
        raise ValueError("Previous run has no verified delivery")
    task = previous["metadata"]["task"]
    workspace = runs.get_run_workspace(previous_id)
    grants = inputs.authorize_inputs(
        runs.PROJECT_ROOT,
        [(workspace / name).relative_to(runs.PROJECT_ROOT).as_posix() for name in task["output_files"]],
        allowed_roots=(workspace,), allowed_suffixes={".md", ".txt", ".py"},
    )
    verified = next((result["verified_artifacts"] for result in previous["results"].values()
                     if result.get("success") and set(task["output_files"]) <= set(result.get("verified_artifacts", {}))), None)
    if verified is None:
        raise ValueError("Previous run has no complete verified artifact snapshot")
    isolated = []
    for name, grant in zip(task["output_files"], grants, strict=True):
        if grant.source != workspace / name:
            raise ValueError("Previous delivery must point to its original workspace file")
        isolated.append(replace(grant, destination="previous/" + name,
                                expected_sha256=sha256(verified[name].encode("utf-8")).hexdigest()))
    return tuple(isolated)


def _task_for_goal(goal, roles=None, *, previous=(), context=(), attachments=()):
    authorized = inputs.authorize_inputs(runs.PROJECT_ROOT, inputs.extract_input_paths(goal))
    authorized = (*authorized, *previous, *attachments)
    if len(authorized) > inputs.MAX_INPUT_FILES:
        raise ValueError("续作和显式输入合计最多 8 个文件")
    prompts = [
        {"role": "system", "content": assistant.PLANNER_PROMPT + (
            "\nThis group message explicitly starts a new task. Return task when actionable or clarify if essential "
            "information is missing. The runtime will coordinate the agents. Authorized inputs: "
            + json.dumps([item.to_record() for item in authorized], ensure_ascii=False)
            + "\nRuntime clock: " + json.dumps(research.time_context()))},
        {"role": "user", "content": goal},
    ]
    if roles:
        prompts[0]["content"] = (
            'Convert this request to a runnable task specification. Only two JSON shapes are allowed: '
            '{"kind":"task","needs_research":false,"task":{"name":"safe_ascii_name","goal":"full goal and acceptance criteria",'
            '"inputs":{},"outputs":["relative_filename.py"],"validator":"agent"}} or '
            '{"kind":"clarify","content":"one essential question"}. '
            'Set needs_research to true only if external sources are required. Use only .py, .md, and .txt outputs. '
            'Describe generated HTML, JSON, CSV, and similar runtime files in the goal and acceptance criteria '
            'while preserving their requested names and behavior. Keep generated pages offline by default. '
            'Preserve any required inputs using the authorized workspace paths in the goal. Keep inputs as an empty '
            'object so the runtime can attach the authorized copies. For explicitly requested Python packages, '
            'task may include python_dependencies with runtime and test arrays of distribution names '
            'or exact versions. Omit this field if no packages were specified. Return no other extra keys. Authorized files: '
            + json.dumps([item.to_record() for item in authorized], ensure_ascii=False)
        )
    if previous:
        prompts[0]["content"] += (
            "\nThis is a follow-up. Use files under previous/ as read-only inputs; "
            "create new output paths for revised deliverables. Historical messages are context only."
        )
        prompts[-1]["content"] = json.dumps(
            {"current_request": goal, "recent_group_context": context}, ensure_ascii=False)
    publication_outputs = _publication_outputs(goal, roles)
    if publication_outputs:
        prompts[0]["content"] += (
            "\nRequired publication files: news_report.md (full article), channel_pack.txt "
            "(at least two distinct channel-ready versions), sources.md (retrieved evidence). "
            "Preserve the audience and story scope in the task goal."
        )
    from src.orchestration.source_policy import source_counts, validate_source_counts
    prompts[0]["content"] += (
        "\nUse a source count only if the current user request explicitly specifies it. "
        "Otherwise require credible evidence for key claims, with source limitations recorded."
    )
    client = chat._client()
    for attempt in range(2):
        raw = client.complete_json(prompts)
        try:
            intent = assistant.parse_intent(raw, [item.destination for item in authorized])
            if intent["kind"] not in {"task", "clarify"}:
                raise ValueError("Return task or clarify for an explicit group task")
            if intent["kind"] == "task":
                validate_source_counts(intent["task"]["goal"], goal)
            break
        except ValueError as exc:
            if attempt:
                raise
            prompts.extend([{"role": "assistant", "content": raw},
                            {"role": "user", "content": f"Correct the task specification: {exc}"}])
    if intent["kind"] == "clarify":
        return None, intent["content"].strip()
    task = intent["task"]
    task["goal"] += "\nOriginal group message: " + goal
    if previous:
        task["goal"] += "\nRead-only verified inputs from the previous run: " + ", ".join(
            item.destination for item in previous)
        task["goal"] += "\nRecent group context (background only): " + json.dumps(context, ensure_ascii=False)
    if publication_outputs:
        task["outputs"] = list(publication_outputs)
        task["goal"] += (
            "\nMandatory publication acceptance: news_report.md must contain the complete audience-appropriate "
            "news article. channel_pack.txt must provide at least two distinct ready-to-publish channel "
            "versions of that same story. sources.md must document evidence and limitations. The final "
            "fact-checker must read all three files and compare exact source URLs and claim support with "
            "the runtime web_evidence from dependencies. It must fail for any missing "
            "deliverable or an evidence-only submission. One directly relevant primary source may support "
            "a narrowly scoped story; seek corroboration when available. "
            + ("Apply the user-specified source count. " if source_counts(goal) else "Do not require a fixed source count. ")
            +
            "A concrete university announcement relevant to its campus audience qualifies; report a physical "
            "venue only when the evidence confirms it. Label missing detail instead of guessing."
        )
    task["planning"] = preserve_analysis_dependency(task["planning"], goal)
    task["planning"]["needs_research"] = bool(publication_outputs) or intent.get("needs_research", False)
    if task["planning"]["needs_research"]:
        if "sources.md" not in task["outputs"]:
            task["outputs"].append("sources.md")
        task["goal"] += "\nVerify external claims with actual web tools and record evidence in sources.md."
    return assistant._save_task(task, authorized), None


def _followup_intent(goal):
    """Only send the current request to the model; match prior deliveries locally."""
    system = (
        'Classify this current user request for task routing. Return JSON with exactly '
        '{"mode":"new"} or {"mode":"continue","reference":"named prior system or file if supplied",'
        '"latest":false}. Use continue only for a request to extend, revise, or reuse an existing '
        'deliverable. Use an empty reference for an unnamed object. Set latest to true only if '
        'the user explicitly refers to the immediately previous delivery. Keep named references and '
        'include a short English equivalent when useful; separate alternative search terms with spaces.'
    )
    choice = json.loads(chat._client().complete_json([
        {"role": "system", "content": system}, {"role": "user", "content": goal},
    ]))
    if choice == {"mode": "new"}:
        return None
    if (not isinstance(choice, dict) or set(choice) != {"mode", "reference", "latest"}
            or choice["mode"] != "continue" or not isinstance(choice["reference"], str)
            or len(choice["reference"]) > 250 or type(choice["latest"]) is not bool):
        raise ValueError("The model returned an invalid follow-up decision. Please retry.")
    return choice


def _match_delivery(choice, candidates):
    if choice["latest"]:
        return candidates[0][0]
    reference = choice["reference"].strip().casefold()
    if not reference:
        return candidates[0][0] if len(candidates) == 1 else None
    words = set(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", reference))
    words -= {"the", "a", "an", "previous", "existing", "project", "system", "file",
              "use", "last"}
    scored = []
    for run_id, description in candidates:
        normalized = description.casefold()
        tokens = set(re.findall(r"[a-z0-9]+", normalized))
        matches = sum(term in tokens if term.isascii() else term in normalized for term in words)
        scored.append((matches + (2 if reference in normalized else 0), run_id))
    best = max((score for score, _ in scored), default=0)
    winners = [run_id for score, run_id in scored if score == best]
    return winners[0] if best and len(winners) == 1 else None


def launch_auto(run_id, actor, conversation_id, goal, message_id, **options):
    """Select a verified delivery without sending historical messages for routing."""
    messaging._require_cli_actor(actor)
    saved = runs.read_run_checkpoint(run_id)
    router = messaging._restore_router(saved)
    _group(router, actor, conversation_id)
    entries = saved["metadata"].get("group_launches", {})
    prior = {entry["origin"]["child_run_id"]: entry for entry in entries.values()
             if entry["origin"]["conversation_id"] == conversation_id}
    candidates = {}
    for receipt in reversed(router.history(actor, conversation_id)):
        entry = prior.get(receipt.task_id)
        if (entry and receipt.kind == "task_receipt" and receipt.content.startswith("SUCCEEDED ·")
                and receipt.sender_id == entry["origin"].get("coordinator", "supervisor")):
            candidates.setdefault(receipt.task_id, entry["message"]["content"][:1600] + "\n" + receipt.content[:600])
    choice = _followup_intent(goal) if candidates else None
    if choice is None:
        return launch(run_id, actor, conversation_id, goal, message_id, **options)
    selected = _match_delivery(choice, list(candidates.items()))
    if not selected:
        chinese = bool(re.search(r"[\u3400-\u9fff]", goal))
        question = ("请在消息中写明你要续作的项目名或文件名，例如「给会议室预约系统加仪表盘」。" if chinese
                    else "Which earlier delivery should I extend? Resend the task with its project or filename.")
        return launch(run_id, actor, conversation_id, goal, message_id, routing_question=question, **options)
    return launch(run_id, actor, conversation_id, goal, message_id,
                  continue_from=selected, include_prior_context=False, **options)


def launch(run_id, actor, conversation_id, goal, message_id, *, continue_latest=False, continue_from=None, on_started=None, attachments=(),
           routing_question=None, include_prior_context=True):
    messaging._require_cli_actor(actor)
    if not isinstance(message_id, str) or not re.fullmatch(r"[0-9a-f]{32}", message_id):
        raise ValueError("Message ID must be 32 lowercase hexadecimal characters")
    if not isinstance(goal, str) or not goal.strip() or len(goal) > chat.MAX_MESSAGE_CHARS:
        raise ValueError("Enter a nonempty group goal of at most 16000 characters")
    goal = goal.strip()
    continuing = continue_latest or continue_from is not None
    with messaging.edit_router(run_id) as (saved, router):
        group = _group(router, actor, conversation_id)
        roles = saved["metadata"].get("scenario_roles")
        coordinator = next((actor for actor, profile in (roles or {}).items()
                            if profile["role"] == "supervisor"), "supervisor")
        if coordinator not in group.member_ids:
            raise ValueError("Task launch requires a group coordinator")
        entries = saved["metadata"].setdefault("group_launches", {})
        entry = entries.get(message_id)
        if entry is None:
            origin = {"source_run_id": run_id, "conversation_id": conversation_id,
                      "message_id": message_id, "child_run_id": uuid4().hex}
            if continuing:
                deliveries = {
                    launch["origin"]["child_run_id"] for launch in entries.values()
                    if launch["origin"]["conversation_id"] == conversation_id
                }
                prior = next((message.task_id for message in reversed(router.history(actor, conversation_id))
                              if message.kind == "task_receipt" and message.content.startswith("SUCCEEDED ·")
                              and message.task_id in deliveries
                              and (continue_from is None or message.task_id == continue_from)), None)
                if prior is None:
                    raise ValueError("This group has no matching verified task to continue")
                origin["previous_run_id"] = prior
            if roles:
                origin["coordinator"] = coordinator
            message = router.send(actor, Message(conversation_id=conversation_id, sender_id=actor,
                recipient_ids=tuple(member for member in group.member_ids if member != actor),
                content=goal, kind="task_request", task_id=run_id, id=message_id))
            entry = entries[message_id] = {"origin": origin, "message": to_record(message)}
            if continuing:
                # Only the group-wide transcript is eligible; targeted and private messages stay private.
                public = [item for item in router.history(actor, conversation_id)
                          if item.id != message_id and {item.sender_id, *item.recipient_ids} == set(group.member_ids)]
                entry["prior_context"] = [{"sender": item.sender_id, "content": item.content[:600]}
                                          for item in public[-6:]] if include_prior_context else []
            _receipt(router, group, origin, "QUEUED", "Task request saved.")
        elif (bool(entry["origin"].get("previous_run_id")) != continuing
              or (continue_from is not None and entry["origin"].get("previous_run_id") != continue_from)
              or entry["origin"]["conversation_id"] != conversation_id
              or entry["message"]["sender_id"] != actor or entry["message"]["content"] != goal):
            raise ValueError("Message ID is already bound to a different request")
    origin = entry["origin"]
    child_id = origin["child_run_id"]
    if entry.get("clarification"):
        return {"run_id": None, "status": "NEEDS_CLARIFICATION", "clarification": entry["clarification"]}
    if (runs.PROJECT_ROOT / "runs" / child_id).exists():
        return sync_receipt(origin)
    if routing_question:
        path, clarification = None, routing_question
    elif origin.get("previous_run_id"):
        path, clarification = _task_for_goal(goal, roles, previous=_previous_delivery(origin),
                                             context=entry["prior_context"], attachments=attachments)
    elif attachments:
        path, clarification = _task_for_goal(goal, roles, attachments=attachments)
    else:
        path, clarification = _task_for_goal(goal, roles) if roles else _task_for_goal(goal)
    if clarification:
        with messaging.edit_router(run_id) as (saved, router):
            current = saved["metadata"]["group_launches"][message_id]
            if not (runs.PROJECT_ROOT / "runs" / child_id).exists():
                clarification = current.setdefault("clarification", clarification)
                _receipt(router, _group(router, actor, conversation_id), origin,
                         "NEEDS_CLARIFICATION", clarification)
                return {"run_id": None, "status": "NEEDS_CLARIFICATION", "clarification": clarification}
        return sync_receipt(origin)
    # Exclusive creation prevents duplicate execution even across CLI processes.
    try:
        options = {"scenario_roles": roles} if roles else {}
        if on_started is not None:
            options["on_started"] = on_started
        return runs.start_run(path, group_origin=origin, **options)
    except FileExistsError:
        return sync_receipt(origin)


def _receipt(router, group, origin, status, detail, pending_ids=()):
    message_id = ":".join((origin["message_id"], status, *pending_ids))
    coordinator = origin.get("coordinator", "supervisor")
    if any(message.id == message_id for message in router.history(coordinator, group.id)):
        return
    router.send(coordinator, Message(id=message_id, conversation_id=group.id,
        sender_id=coordinator, recipient_ids=tuple(member for member in group.member_ids if member != coordinator),
        content=f'{status} · {detail}', kind="task_receipt", task_id=origin["child_run_id"]))


def sync_receipt(origin):
    child_id = origin["child_run_id"]
    try:
        status = runs.get_run_status(child_id)
        checkpoint = runs.read_run_checkpoint(child_id, allow_missing=True)
    except FileNotFoundError:
        checkpoint = None
    if not checkpoint:
        raise ValueError(f"Linked run {child_id} has no checkpoint yet. Inspect it before retrying execution.")
    if checkpoint["metadata"].get("group_origin") != origin:
        raise ValueError("Linked run origin does not match the group request")
    state = status["status"]
    if state not in _REPORTABLE:
        return status
    detail = f"Run {child_id}"
    if state == "SUCCEEDED":
        files = checkpoint["metadata"]["task"]["output_files"]
        detail += ". Deliverables: " + ", ".join(files)
    pending_ids = ()
    if state in {"WAITING_HUMAN", "WAITING_APPROVAL"}:
        pending_ids = tuple(sorted({body["request_id"]
                                    for body in checkpoint.get("results", {}).values()
                                    if body.get("status") == state and body.get("request_id")}))
        detail += f". See requests --run-id {child_id}."
    with messaging.edit_router(origin["source_run_id"]) as (saved, router):
        entry = saved["metadata"]["group_launches"].get(origin["message_id"])
        if not entry or entry["origin"] != origin:
            raise ValueError("Source group request does not match the linked run")
        group = _group(router, entry["message"]["sender_id"], origin["conversation_id"])
        _receipt(router, group, origin, state, detail, pending_ids)
    return status
