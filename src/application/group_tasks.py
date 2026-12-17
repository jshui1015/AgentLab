"""Launch a Graph run from a durable message in an existing group."""
import json
import re
from dataclasses import replace
from hashlib import sha256
from pathlib import PurePosixPath
from uuid import uuid4

from src.application import assistant, chat, inputs, messaging, research, runs
from src.orchestration.artifacts import ARTIFACT_SUFFIXES, EXECUTION_STACK_RULE, MAX_ARTIFACT_FILES
from src.orchestration.models import Message, to_record
from src.orchestration.input_limits import (MAX_SCAN_BYTES, collect_input_limits, input_limit_prompt,
                                            input_limit_question, is_resource_decision,
                                            validate_input_limit_plan)
from src.orchestration.planning import preserve_analysis_dependency
from src.sandbox.dependencies import validate_dependencies

_REPORTABLE = {"WAITING_HUMAN", "WAITING_APPROVAL", "UNKNOWN", "SUCCEEDED", "FAILED", "CANCELLED"}
_DELIVERY_QUESTION = "Which earlier delivery should I extend? Resend the task with its project or filename."
_DELIVERY_QUESTION_ZH = "请在消息中写明你要续作的项目名或文件名，例如「给会议室预约系统加仪表盘」。"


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


def _selects_proposal_only(answer, question=""):
    if not isinstance(answer, str):
        return False
    answer = answer.strip()
    if re.fullmatch(r"(?:option\s*)?a[.)]?", answer, re.I):
        if not isinstance(question, str):
            return False
        option = re.search(r"\(a\)(.*?)(?=,\s*or\s*\(b\)|\s+or\s+\(b\)|$)",
                           question, re.I | re.S)
        if not option:
            return False
        answer = option.group(1)
    return bool(
        re.search(r"\b(?:proposal|propose|candidate)\b", answer, re.I)
        and (re.search(r"\bonly\b", answer, re.I)
             or re.search(r"\bbefore\s+(?:any\s+)?draft", answer, re.I))
    )


def _clarification_selects_proposal_only(clarifications):
    return any(
        _selects_proposal_only(item.get("answer"), item.get("question", ""))
        for item in clarifications if isinstance(item, dict)
    )


def _previous_delivery(origin):
    previous_id = origin["previous_run_id"]
    previous = runs.read_run_checkpoint(previous_id)
    link = previous["metadata"].get("group_origin", {})
    if (link.get("source_run_id"), link.get("conversation_id")) != (
            origin["source_run_id"], origin["conversation_id"]):
        raise ValueError("Previous run belongs to a different group")
    from src.evaluation.validation_summary import deployable
    if not deployable(runs.get_run_status(previous_id)):
        raise ValueError("Previous run has no verified delivery")
    task = previous["metadata"]["task"]
    workspace = runs.get_run_workspace(previous_id).resolve()
    project_root = runs.PROJECT_ROOT.resolve()
    grants = inputs.authorize_inputs(
        project_root,
        [(workspace / name).relative_to(project_root).as_posix() for name in task["output_files"]],
        allowed_roots=(workspace,), allowed_suffixes=ARTIFACT_SUFFIXES, max_files=MAX_ARTIFACT_FILES,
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
    return tuple(isolated), previous["metadata"].get("python_dependencies") or task.get("python_dependencies")


def _preserve_previous_runtime(task, previous, previous_dependencies):
    """Keep verified template trees when the continuation replaces a Python app."""
    inherited = {PurePosixPath(item.destination).relative_to("previous") for item in previous}
    replaced_modules = {PurePosixPath(path) for path in task["outputs"]} & inherited
    replaced_modules = {path for path in replaced_modules if path.suffix == ".py"}
    if not replaced_modules:
        return
    template_roots = {path.parent / "templates" for path in replaced_modules}
    static_roots = {path.parent / "static" for path in replaced_modules}
    missing_templates = sorted(
        path.as_posix() for path in inherited
        if path.as_posix() not in task["outputs"] and (
            (path.suffix.lower() == ".html" and any(root in path.parents for root in template_roots))
            or (path.suffix.lower() in {".css", ".js"} and any(root in path.parents for root in static_roots))
        )
    )
    if missing_templates:
        task["outputs"].extend(missing_templates)
        task["goal"] += (
            "\nPreserve the existing application routes. Include these verified templates and static assets "
            "at their listed output paths: " + ", ".join(missing_templates) + ". "
            "The template producer must declare the corresponding previous/ files as inputs and "
            "copy them unless the requested change requires updating them. Test the preserved routes "
            "using only the new application files."
        )
    if previous_dependencies:
        current = task.get("python_dependencies") or {"runtime": [], "test": []}
        prior = validate_dependencies(previous_dependencies)["runtime"]
        declared = {spec.split("==", 1)[0]: spec for spec in prior}
        declared.update({spec.split("==", 1)[0]: spec for spec in current["runtime"]})
        task["python_dependencies"] = validate_dependencies({
            "runtime": list(declared.values()), "test": current["test"],
        })


def _task_for_goal(goal, roles=None, *, previous=(), context=(), attachments=(),
                   original_user_request=None, clarifications=(), previous_dependencies=None):
    authorized = inputs.authorize_inputs(runs.PROJECT_ROOT, inputs.extract_input_paths(goal))
    if len(authorized) + len(attachments) > inputs.MAX_INPUT_FILES:
        raise ValueError(f"显式输入和上传合计最多 {inputs.MAX_INPUT_FILES} 个文件")
    authorized = (*authorized, *previous, *attachments)
    user_goal = original_user_request or goal
    limits = collect_input_limits(
        (item.destination, item.read_snapshot().decode("utf-8-sig"))
        for item in authorized if item.size <= MAX_SCAN_BYTES
        and not item.destination.startswith("previous/")
        and PurePosixPath(item.destination).suffix.lower() in {".txt", ".md"}
    ) if is_resource_decision(user_goal) else []
    question = input_limit_question(limits, user_goal, clarifications)
    if question:
        return None, question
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
            '"inputs":{},"outputs":["relative_filename.py"],"validator":"agent",'
            '"feature_entries":[{"name":"Page name","path":"reports/weekly","purpose":"What users do there"}]}} or '
            '{"kind":"clarify","content":"one essential question"}. '
            'Set needs_research to true only if external sources are required. Outputs must be individual supported files; never list a directory or a trailing-slash path such as app/. If the app uses an app/ directory, list its concrete files (for example app.py and models.py) instead. '
            'List the actual HTML when requested as a deliverable, not only its generator. '
            'For document requests, report validation results in the document and keep helper checks internal. '
            'List a checking script as a deliverable only when the user asks to receive runnable checking code. '
            'Describe runtime-only HTML, JSON, CSV, and similar files in the goal and acceptance criteria '
            'while preserving their requested names and behavior. Do not impose offline-only or local-browser '
            'storage when the request describes a team/shared workflow. If a data-source or concurrency choice '
            'would limit who can see or safely update records, ask before choosing it. For date-range metrics, '
            'ask when alternative definitions materially change the result; otherwise state and document the '
            'chosen convention. Follow-up tasks must use verified previous artifacts as the authoritative '
            'interface and data schema, not substitute fabricated production records. '
            "For web apps/sites/pages, declare feature_entries for only this round's new or modified user-facing "
            'pages. Each entry has name, site-relative path, purpose. Optional visible_text must be an array '
            'of 1–6 individual short text strings actually visible on the page, not an object or a combined '
            'comma-separated list of different controls. A feature path is its landing page: its name must match a heading there, and visible_text must be present on that exact initial page with empty storage. Do not require detail-page booking controls or per-record Cancel buttons on a resource-list page. Test downstream interactions separately. Reuse actual existing navigation labels and headings for unchanged inherited pages, rather than inventing new ones. Optional implementation_files must be a subset '
            'of task.outputs; omit it when file ownership is not yet known. Never reference previous/ inputs '
            'as current output ownership. A continuation may '
            'replace a file with the same name as a previous/ input; describe the current output package, not the '
            'historical file. Never provide a complete URL in a feature entry. '
            'Preserve any required inputs using the authorized workspace paths in the goal. Keep inputs as an empty '
            'object so the runtime can attach the authorized copies. For explicitly requested Python packages, '
            'task may include python_dependencies with runtime and test arrays of distribution names '
            'or exact versions. Omit this field if no packages were specified. Return no other extra keys. Authorized files: '
            + json.dumps([item.to_record() for item in authorized], ensure_ascii=False)
        )
    prompts[0]["content"] += "\n" + EXECUTION_STACK_RULE
    prompts[0]['content'] += (
        ' Feature entries must name actual concrete navigable pages, never Flask route templates '
        'such as /rooms/<int:room_id> or their percent-encoded forms. For a resource-specific page '
        'whose identifier is not known yet, declare the resource-list/home page that users enter first, '
        'and require navigation to actual existing resources during browser validation. '
        'Do not add new product features, such as analytics, beyond the current user request. '
        'Necessary implementation details are allowed, but must not become invented user requirements.')
    if limits:
        prompts[0]["content"] += "\n" + input_limit_prompt(limits)
    if previous:
        prompts[0]["content"] += (
            "\nThis is a follow-up. Use files under previous/ as read-only inputs; "
            "write revised deliverables in the new workspace at their original application-relative paths (for example index.html, not updated/index.html). The workspace itself is new; do not invent an updated/ directory. Historical messages are context only. "
            "The listed previous/ inputs are the authorized verified delivery itself; no host workspace path is needed. "
            "When the requested file is present, proceed from that file rather than asking which delivery or permission to modify it. "
            "A request to revise a document is not a request to modify the application described inside the document. "
            "Preserve the requested artifact type and scope. Ask only for genuinely missing material requirements."
        )
        if previous_dependencies:
            prompts[0]["content"] += (
                " The preceding application declared these Python packages: "
                + json.dumps(previous_dependencies) + ". Declare any additional packages needed by this change."
            )
        prompts[-1]["content"] = json.dumps(
            {"current_request": goal, "recent_group_context": context}, ensure_ascii=False)
    newsroom_outputs = _publication_outputs(user_goal, roles)
    delegated_selection = bool(newsroom_outputs and re.search(
        r"\b(?:choose|select|pick|find|identify)\b.{0,100}\b(?:event|story|topic)\b"
        r"|(?:选择|挑选|寻找|选定).{0,32}(?:事件|选题|新闻)",
        user_goal, re.I | re.S,
    ))
    user_instructions = "\n".join([user_goal, *(item["answer"] for item in clarifications)])
    needs_selection_approval = delegated_selection and (
        _clarification_selects_proposal_only(clarifications)
        or _selects_proposal_only(user_goal)
        or re.search(r"wait for (?:my|user) (?:approval|confirmation)|before drafting.*confirm|等待.*确认|确认后再.*写",
                     user_instructions, re.I | re.S)
    )
    publication_outputs = () if needs_selection_approval else newsroom_outputs
    if publication_outputs:
        prompts[0]["content"] += (
            "\nRequired publication files: news_report.md (full article), channel_pack.txt "
            "(at least two distinct channel-ready versions), sources.md (retrieved evidence). "
            "Preserve the audience and story scope in the task goal."
        )
    from src.orchestration.source_policy import drop_implicit_source_counts, source_counts, validate_source_counts
    prompts[0]["content"] += (
        "\nUse a source count only if the current user request explicitly specifies it. "
        "Otherwise require credible evidence for key factual claims, with source limitations recorded. "
        "For fact-checks and evidence reviews, treat requested claims as questions to assess, not results to prove. "
        "Do not add unrequested subtopics or a predetermined conclusion. A specific, clearly documented evidence gap "
        "can satisfy an investigate/examine requirement when relevant evidence addresses the core question; "
        "do not treat that gap as proof either way. "
        "For simulations, preserve the distinction between assumptions, computed scenarios and empirical claims. "
        "Do not invent mandatory historical figures, years, named benchmarks or source types. "
        "For a request to illustrate potential losses, an explicitly hypothetical stress calculation is valid; "
        "historical figures are optional unless the user asks for them. Cite empirical claims you choose to include."
        "\nIf the user delegates story selection, research a candidate without asking them to supply one. "
        "If they ask to approve the candidate before drafting, this run must deliver only an evidence-backed "
        "proposal (event, date, link, and audience relevance). Wait for a later request before drafting "
        "or preparing publication copy."
    )
    if re.search(r"\b(?:investment proposal|invest(?:ment)? in (?:us )?stocks|portfolio allocation)\b",
                 goal, re.I):
        prompts[0]["content"] += (
            "\nFor a simulated personal-investment proposal, keep the document educational and illustrative, "
            "not a personalized trade instruction. Keep research proportional to the proposal: use a small "
            "allocation (no more than four securities unless the user asks otherwise) and research only "
            "securities selected for that allocation, not a long catalog of alternatives. For selected ETFs, "
            "verify allocation-relevant facts such as expense ratio and representative holdings from accessible "
            "official issuer pages or their linked holdings data, and cite the exact URLs and retrieval dates. "
            "Prefer products whose primary evidence is retrievable; if a product source is inaccessible, try an "
            "official linked data file or choose an accessible equivalent. Never fill gaps with guessed values. "
            "Do not allocate any amount to a security unless supporting evidence was actually fetched during this "
            "run. Every selected ETF must have fetched official issuer evidence for both its expense ratio and "
            "representative holdings; a title-only page or search snippet is not sufficient. Every selected "
            "individual stock must have a fetched official issuer or regulator source supporting the stated "
            "business rationale. If evidence is unavailable after bounded attempts, exclude the security and use "
            "fewer holdings—even a single fully evidenced fund—rather than allocating to it with a caveat. Make "
            "these evidence requirements explicit in the plan's acceptance criteria and independent review. "
            "Keep allocations in HKD unless a current FX rate is retrieved from an official source and its exact "
            "URL and retrieval date are cited; otherwise omit USD conversions rather than inventing a rate. "
            "Do not make historical valuation, return, or drawdown-likelihood claims without a dated source in "
            "the evidence log; describe unsupported percentages only as hypothetical scenarios. A validation "
            "section may report only checks actually run or reviews recorded in the task results; never claim "
            "tests, calculations, or a live re-fetch that did not occur. "
            "Do not include tax, estate, or regulatory-rate claims unless verified from an official authority; "
            "otherwise omit them or label them as unresolved questions, not facts. Acceptance criteria must cover "
            "only selected securities and facts used in the proposal, not rejected alternatives."
        )
    client = chat._client()
    correction = []
    for attempt in range(3):
        raw = client.complete_json([*prompts, *correction])
        try:
            intent = assistant.parse_intent(raw, [item.destination for item in authorized])
            if intent["kind"] not in {"task", "clarify"}:
                raise ValueError("Return task or clarify for an explicit group task")
            if intent["kind"] == "task":
                intent["task"]["goal"] = drop_implicit_source_counts(intent["task"]["goal"], goal)
                validate_source_counts(intent["task"]["goal"], goal)
                validate_input_limit_plan(limits, (intent["task"]["goal"],), user_goal, clarifications)
            break
        except ValueError as exc:
            # Task-spec failures precede child-run creation; retain their raw
            # response outside the not-yet-existing child workspace.
            from src.llm.protocol_evidence import save as save_spec_failure
            save_spec_failure(runs.PROJECT_ROOT / 'runs' / 'protocol_failures' / 'group_task_specs',
                              'group_task_spec', raw, exc, attempt)
            if attempt == 2:
                raise
            correction = [{"role": "system", "content": (
                f"Your previous response was rejected: {exc}. Generate a fresh, short JSON object using "
                "one of the two specified shapes. End at the closing brace. Preserve the original goal "
                "and clarification answers. Keep task.goal concise and use supported output paths. "
                + EXECUTION_STACK_RULE
            )}]
    if intent["kind"] == "clarify" and not delegated_selection:
        return None, intent["content"].strip()
    if intent["kind"] == "clarify":
        intent = assistant.parse_intent(json.dumps({
            "kind": "task", "needs_research": True,
            "task": {
                "name": "newsroom_coverage", "inputs": {}, "validator": "agent",
                "goal": "Find a specific recent event, verify its date and details from public sources, "
                        "and explain why it matters to the requested audience.",
                "outputs": ["story_proposal.md", "sources.md"] if needs_selection_approval else list(publication_outputs),
            },
        }))
    task = intent["task"]
    if needs_selection_approval:
        task["outputs"] = ["story_proposal.md", "sources.md"]
        task["goal"] = (
            "Use web search and page retrieval to find and verify a specific recent event within the user's scope. "
            "Deliver only a candidate proposal with the event, date, evidence links and audience relevance. "
            "Wait for the user's confirmation in a later request before writing any article or publication copy."
        )
    task["goal"] += "\nOriginal group message: " + goal
    task["original_user_request"] = original_user_request or goal
    task["clarifications"] = list(clarifications)
    task["requirement_tracking"] = True
    if previous:
        task["goal"] += "\nRead-only verified inputs from the previous run: " + ", ".join(
            item.destination for item in previous)
        task["goal"] += "\nRecent group context (background only): " + json.dumps(context, ensure_ascii=False)
        _preserve_previous_runtime(task, previous, previous_dependencies)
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
    task["planning"]["needs_research"] = bool(newsroom_outputs) or intent.get("needs_research", False)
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


def _answers_pending_question(goal, pending):
    decision = json.loads(chat._client().complete_json([
        {"role": "system", "content": (
            'Route a chat reply to an open clarification. Give one JSON object with key "route". '
            'Use "answer" when the latest message provides requested details, narrows the same task, '
            'or authorizes proceeding. Use "new" only for a clearly unrelated request or explicit reset. '
            'Example: question "Which room should it support?", reply "Room A only, please proceed" '
            '=> {"route":"answer"}. Reply "Write a separate article about merge sort" => {"route":"new"}.'
        )},
        {"role": "user", "content": json.dumps({
            "previous_request": pending["message"]["content"],
            "question": pending["clarification"],
            "latest_message": goal,
        }, ensure_ascii=False)},
    ]))
    if decision == {"route": "answer"}:
        return True
    if decision == {"route": "new"}:
        return False
    raise ValueError("Could not classify the reply to the pending question. Please retry.")


def launch_auto(run_id, actor, conversation_id, goal, message_id, **options):
    result = _launch_auto(run_id, actor, conversation_id, goal, message_id, **options)
    from src.application.conversation_service import record_result,queued_changes,finish_changes,change_goal
    record_result('group:'+conversation_id, message_id, result)
    from src.evaluation.validation_summary import deployable
    if deployable(result) and result.get('run_id'):
        changes=queued_changes(result['run_id'])
        if changes:
            update_id=sha256((':'.join(row['message_id'] for row in changes)+':apply').encode()).hexdigest()[:32]
            updated=launch(run_id,actor,conversation_id,change_goal(changes),update_id,
                continue_from=result['run_id'],include_prior_context=False,**options)
            finish_changes(changes,updated)
            record_result('group:'+conversation_id,message_id,updated)
            result=updated
    return result


def _launch_auto(run_id, actor, conversation_id, goal, message_id, **options):
    """Select a verified delivery without sending historical messages for routing."""
    messaging._require_cli_actor(actor)
    saved = runs.read_run_checkpoint(run_id)
    router = messaging._restore_router(saved)
    _group(router, actor, conversation_id)
    entries = saved["metadata"].get("group_launches", {})
    if message_id in entries:
        previous = entries[message_id]["origin"].get("previous_run_id")
        return launch(run_id, actor, conversation_id, goal, message_id,
                      continue_from=previous, include_prior_context=False, **options)
    history = tuple(router.history(actor, conversation_id))
    control_reply_id=sha256((message_id+':app-control').encode()).hexdigest()[:32]
    previous_control=next((m for m in history if m.kind=='app_control' and m.id==control_reply_id),None)
    if previous_control:
        return {'run_id':previous_control.task_id or '', 'status':'APP_CONTROL','content':previous_control.content}
    from src.application.app_controls import route_request, respond as app_response
    associated = {entry["origin"]["child_run_id"] for entry in entries.values()
                  if entry["origin"]["conversation_id"] == conversation_id}
    # Clarification/queued receipts can refer to a run that does not exist yet.
    # Lifecycle commands target a verified delivery, never such a placeholder.
    current_app = next((m.task_id for m in reversed(history)
        if m.kind=='task_receipt' and m.task_id in associated
        and m.content.startswith(('SUCCEEDED','Task status: SUCCEEDED','任务状态：SUCCEEDED'))),None)
    from src.application.app_controls import task_context
    active_task=None
    seen=set()
    for receipt in reversed(history):
        if receipt.kind=='task_receipt' and receipt.task_id in associated and receipt.task_id not in seen:
            seen.add(receipt.task_id)
            context_state=task_context(receipt.task_id,include_terminal=True)
            if context_state is not None:
                active_task=context_state if context_state.get('active',True) else None
                break
            if len(seen)>=8:break
    prior={entry['origin']['child_run_id']:entry for entry in entries.values()
           if entry['origin']['conversation_id']==conversation_id}
    candidates={}
    for receipt in reversed(history):
        entry=prior.get(receipt.task_id)
        if (entry and receipt.kind=='task_receipt' and receipt.content.startswith('SUCCEEDED ·')
                and receipt.sender_id==entry['origin'].get('coordinator','supervisor')):
            original=entry.get('original_goal',entry.get('message',{}).get('content',''))
            answers='\n'.join(item['answer'] for item in entry.get('clarification_answers',()))
            candidates.setdefault(receipt.task_id,'\n'.join((original[:1600],answers[:600],receipt.content[:600])))
    pending_route=saved['metadata'].get('pending_conversation_routes',{}).get(conversation_id)
    if pending_route and (pending_route.get('sender_id')!=actor or pending_route.get('answered_by') or pending_route.get('superseded_by')):pending_route=None
    pending_task=next((entries[m.id] for m in reversed(history) if m.id in entries and m.sender_id==actor
        and entries[m.id].get('clarification') and not entries[m.id].get('answered_by') and not entries[m.id].get('superseded_by')),None)
    pending_context=pending_route or ({'request':pending_task.get('original_goal',pending_task['message']['content']),
        'question':pending_task['clarification'],'answers':pending_task.get('clarification_answers',())} if pending_task else None)
    route=None
    from src.storage.conversation_store import DuplicateMessage
    try:route=route_request(goal,current_app,history=history,active_task=active_task,
                           candidates=list(candidates.items()),pending=pending_context,
                           conversation_key="group:"+conversation_id,message_id=message_id)
    except DuplicateMessage as exc:return {'status':'DUPLICATE','run_id':(active_task or {}).get('run_id') or current_app,'content':str(exc)}
    except (OSError,ValueError) as exc:
        # A transport/provider failure is not an app-control decision. Surface the
        # real cause and record nothing, so retrying the same message is allowed.
        zh=bool(re.search(r'[\u3400-\u9fff]',goal))
        reason=str(exc) or type(exc).__name__
        return {'status':'ROUTE_UNAVAILABLE','run_id':current_app or '','error':reason,
                'content':('暂时无法理解这条消息，未执行任何操作：' if zh else 'I could not interpret this message and no operation was started: ')+reason+
                          ('。请稍后重试。' if zh else ' Please retry.')}
    else:
        app_action=('clarify' if route['kind']=='clarify' else 'task_control' if route['target']=='task' else route['action']) if route and route['kind'] in {'control','clarify'} else None
    if route:
        with messaging.edit_router(run_id) as (current,current_router):
            _group(current_router,actor,conversation_id)
            current['metadata'].setdefault('conversation_route_decisions',{})[message_id]={
                'request':goal,**{key:route.get(key) for key in ('kind','action','target','target_run','answers_pending','question')}}
        if route['kind'] in {'new','continue'}:
            selected=route['target_run'] if route['kind']=='continue' else None
            if selected and selected not in candidates:raise ValueError('Continuation target is not a verified delivery in this conversation')
            if route['answers_pending'] and pending_route:
                return launch(run_id,actor,conversation_id,goal,message_id,continue_from=selected,
                    routing_parent=pending_route['message_id'],include_prior_context=False,**options)
            if route['answers_pending'] and pending_task:
                return launch(run_id,actor,conversation_id,goal,message_id,continue_from=selected or pending_task['origin'].get('previous_run_id'),
                    clarification_parent=pending_task['origin']['message_id'],include_prior_context=False,**options)
            if pending_context:
                with messaging.edit_router(run_id) as (current,current_router):
                    if pending_route:current['metadata']['pending_conversation_routes'][conversation_id]['superseded_by']=message_id
                    elif pending_task:current['metadata']['group_launches'][pending_task['origin']['message_id']]['superseded_by']=message_id
            return launch(run_id,actor,conversation_id,route['request'],message_id,continue_from=selected,include_prior_context=False,**options)
    conversation_answer=None
    if route and route['kind'] in {'discuss','answer','progress','change','pause','resume'}:
        from src.application.conversation_service import immediate_reply
        target_for_reply=(active_task.get('run_id') if active_task else None) or route.get('target_run') or current_app
        conversation_answer=immediate_reply(route, target_for_reply,
            history=[{'role':'user' if m.sender_id==actor else 'assistant','content':m.content} for m in history[-8:]])
        if route.get('_execution_result'):
            from src.application.conversation_service import record_result
            record_result('group:'+conversation_id,message_id,route['_execution_result'])
        if route['kind']=='discuss':
            from src.application.conversation_service import record_result
            record_result('group:'+conversation_id,message_id,{'proposal':conversation_answer})
        app_action='conversation'
    if app_action:
        reply_id = sha256((message_id + ":app-control").encode()).hexdigest()[:32]
        previous_reply = next((m for m in history if m.id == reply_id), None)
        if previous_reply:
            return {"run_id": previous_reply.task_id or "", "status": "APP_CONTROL", "content": previous_reply.content}
        associated = {entry["origin"]["child_run_id"] for entry in entries.values()
                      if entry["origin"]["conversation_id"] == conversation_id}
        exec_result = route.get('_execution_result') if route else None
        target = (exec_result.get('run_id') if isinstance(exec_result, dict) and exec_result.get('run_id') else None) or (route.get('target_run') if conversation_answer else current_app)
        answer = conversation_answer or (route['question'] if route and route['kind']=='clarify' else app_response(goal,target,action=app_action))
        with messaging.edit_router(run_id) as (current, current_router):
            group = _group(current_router, actor, conversation_id)
            roles = current["metadata"].get("scenario_roles", {})
            if route and route['kind']=='clarify':
                original=pending_context['request'] if route['answers_pending'] and pending_context else goal
                answers=list(pending_context.get('answers',())) if route['answers_pending'] and pending_context else []
                if route['answers_pending']:answers.append({'question':pending_context['question'],'answer':goal})
                routes=current['metadata'].setdefault('pending_conversation_routes',{})
                if routes.get(conversation_id):current['metadata'].setdefault('conversation_route_history',[]).append(routes[conversation_id])
                routes[conversation_id]={'message_id':message_id,'sender_id':actor,'request':original,'question':answer,'answers':answers,
                    'candidates':list(candidates.items())}
            elif route and pending_route and route['answers_pending']:
                current['metadata']['pending_conversation_routes'][conversation_id]['answered_by' if route['answers_pending'] else 'superseded_by']=message_id
            speaker = next((key for key,value in roles.items() if value["role"] == "supervisor"),
                           next(member for member in group.member_ids if not member.startswith("human:")))
            current_router.send(actor, Message(conversation_id=conversation_id,sender_id=actor,
                recipient_ids=tuple(m for m in group.member_ids if m!=actor),content=goal,kind="app_control",task_id=target,id=message_id))
            current_router.send(speaker, Message(conversation_id=conversation_id,sender_id=speaker,
                recipient_ids=tuple(m for m in group.member_ids if m!=speaker),content=answer,kind="app_control",task_id=target,id=reply_id))
        returned_status = exec_result.get('status') if isinstance(exec_result, dict) and exec_result.get('status') else "APP_CONTROL"
        return {"run_id":target or "", "status":returned_status, "content":answer}

    latest = next((entries[message.id] for message in reversed(history)
                   if message.id in entries and message.sender_id == actor), None)
    if (latest and not latest.get("clarification")
            and latest["message"]["content"] == goal.strip()
            and not (runs.PROJECT_ROOT / "runs" / latest["origin"]["child_run_id"]).exists()):
        # A rejected task specification leaves the recorded request reusable.
        origin = latest["origin"]
        return launch(run_id, actor, conversation_id, goal, origin["message_id"],
                      continue_from=origin.get("previous_run_id"), include_prior_context=False, **options)
    pending = next((entries[message.id] for message in reversed(history)
                    if message.id in entries and message.sender_id == actor
                    and entries[message.id].get("clarification")
                    and not entries[message.id].get("answered_by") and not entries[message.id].get("superseded_by")), None)
    prior = {entry["origin"]["child_run_id"]: entry for entry in entries.values()
             if entry["origin"]["conversation_id"] == conversation_id}
    candidates = {}
    for receipt in reversed(history):
        entry = prior.get(receipt.task_id)
        if (entry and receipt.kind == "task_receipt" and receipt.content.startswith("SUCCEEDED ·")
                and receipt.sender_id == entry["origin"].get("coordinator", "supervisor")):
            original = entry.get("original_goal", entry["message"]["content"])
            answers = "\n".join(item["answer"] for item in entry.get("clarification_answers", ()))
            description = "\n".join((original[:1600], answers[:600], receipt.content[:600]))
            candidates.setdefault(receipt.task_id, description)
    if pending and _answers_pending_question(goal, pending):
        question = pending["clarification"]
        choosing_delivery = question in (_DELIVERY_QUESTION, _DELIVERY_QUESTION_ZH)
        selected = pending["origin"].get("previous_run_id")
        if choosing_delivery:
            selected = _match_delivery({"reference": goal, "latest": False}, list(candidates.items()))
        return launch(run_id, actor, conversation_id, goal, message_id,
                      clarification_parent=pending["origin"]["message_id"],
                      continue_from=selected, include_prior_context=False,
                      routing_question=question if choosing_delivery and not selected else None,
                      **options)
    choice = _followup_intent(goal) if candidates else None
    if choice is None:
        return launch(run_id, actor, conversation_id, goal, message_id, **options)
    selected = _match_delivery(choice, list(candidates.items()))
    if not selected:
        question = _DELIVERY_QUESTION_ZH if re.search(r"[\u3400-\u9fff]", goal) else _DELIVERY_QUESTION
        return launch(run_id, actor, conversation_id, goal, message_id, routing_question=question, **options)
    return launch(run_id, actor, conversation_id, goal, message_id,
                  continue_from=selected, include_prior_context=False, **options)


def launch(run_id, actor, conversation_id, goal, message_id, *, continue_latest=False, continue_from=None, on_started=None, attachments=(),
           routing_question=None, include_prior_context=True, clarification_parent=None, routing_parent=None):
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
            if routing_parent:
                parent=saved['metadata'].get('pending_conversation_routes',{}).get(conversation_id)
                if (not parent or parent['message_id']!=routing_parent or parent.get('sender_id')!=actor
                        or parent.get('answered_by') or parent.get('superseded_by')):
                    raise ValueError('The pending conversation route changed. Please retry your reply.')
                entry.update(original_goal=parent['request'],clarification_answers=[*parent.get('answers',()),{'question':parent['question'],'answer':goal}])
                parent['answered_by']=message_id
            if clarification_parent:
                parent = entries.get(clarification_parent)
                if (not parent or not parent.get("clarification") or parent.get("answered_by")
                        or parent["origin"]["conversation_id"] != conversation_id
                        or parent["message"]["sender_id"] != actor):
                    raise ValueError("The pending question changed. Please resend your reply.")
                original = parent.get("original_goal", parent["message"]["content"])
                answers = [*parent.get("clarification_answers", ()),
                           {"question": parent["clarification"], "answer": goal}]
                entry.update(original_goal=original, clarification_answers=answers)
                parent["answered_by"] = message_id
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
    # Persist development context independently of application lifecycle messages.
    with messaging.edit_router(run_id) as (current, current_router):
        request = current["metadata"]["group_launches"][message_id]
        request["request_context"] = {
            "request_id": message_id,
            "original_goal": entry.get("original_goal", entry["message"]["content"]),
            "clarification_questions_and_answers": list(entry.get("clarification_answers", ())),
            "intent": "continuation" if origin.get("previous_run_id") else "new_task",
            "parent_run_id": origin.get("previous_run_id"),
            "current_run_id": child_id,
            "inherited_artifact_snapshot": request.get("request_context", {}).get("inherited_artifact_snapshot", {}),
        }
    if entry.get("clarification"):
        return {"run_id": None, "status": "NEEDS_CLARIFICATION", "clarification": entry["clarification"]}
    if (runs.PROJECT_ROOT / "runs" / child_id).exists():
        return sync_receipt(origin)
    if entry.get("clarification_answers"):
        goal = entry["original_goal"] + "\n\nUser clarification replies (latest takes precedence):\n" + "\n".join(
            f"Question: {item['question']}\nUser reply: {item['answer']}"
            for item in entry["clarification_answers"]
        )
    if routing_question:
        path, clarification = None, routing_question
    elif origin.get("previous_run_id"):
        previous, previous_dependencies = _previous_delivery(origin)
        with messaging.edit_router(run_id) as (current, current_router):
            context = current["metadata"]["group_launches"][message_id]["request_context"]
            snapshot = {item.destination: item.expected_sha256 for item in previous}
            if context["inherited_artifact_snapshot"] and context["inherited_artifact_snapshot"] != snapshot:
                raise ValueError("Verified parent snapshot changed; continuation requires a new request")
            context["inherited_artifact_snapshot"] = snapshot
        path, clarification = _task_for_goal(
            goal, roles, previous=previous, context=entry["prior_context"],
            attachments=attachments,
            original_user_request=entry.get("original_goal", entry["message"]["content"]),
            clarifications=entry.get("clarification_answers", ()),
            previous_dependencies=previous_dependencies)
    elif attachments:
        path, clarification = _task_for_goal(
            goal, roles, attachments=attachments,
            original_user_request=entry.get("original_goal", entry["message"]["content"]),
            clarifications=entry.get("clarification_answers", ()))
    else:
        path, clarification = _task_for_goal(
            goal, roles, original_user_request=entry.get("original_goal", entry["message"]["content"]),
            clarifications=entry.get("clarification_answers", ())) if roles else _task_for_goal(
                goal, original_user_request=entry.get("original_goal", entry["message"]["content"]),
                clarifications=entry.get("clarification_answers", ()))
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
    if state == "SUCCEEDED" and status.get("delivery_status") == "FAILED":
        detail += ". Execution finished, but delivery verification failed."
    elif state == "SUCCEEDED":
        task=checkpoint["metadata"]["task"]
        files=task["output_files"]
        previous_id=origin.get('previous_run_id')
        if previous_id:
            previous=runs.read_run_checkpoint(previous_id)
            previous_task=previous['metadata']['task']
            previous_name=previous_task.get('name') or ', '.join(previous_task.get('output_files',()))
            changes=task.get('feature_entries') or []
            if changes:
                description='; '.join(item['name']+' — '+item['purpose'] for item in changes)
            else:
                description=(task.get('original_user_request') or task.get('goal') or '').strip()[:500]
            chinese=bool(re.search(r'[\u3400-\u9fff]',task.get('original_user_request','') or task.get('goal','')))
            if chinese:
                detail+=f"。基于已有交付「{previous_name}」（运行 {previous_id}），本轮新增或修改：{description}"
            else:
                detail+=f". Based on existing delivery {previous_name} (run {previous_id}), this continuation added or updated: {description}"
        if task.get('feature_entries'):
            try:
                from src.application import deployments
                deployment=deployments.status(child_id,inspect_container=False)
            except (OSError,ValueError) as exc:
                deployment={'status':'UNAVAILABLE','error':str(exc)}
            verification=deployment.get('entry_verification') or {}
            from src.application.app_controls import access_status
            if access_status(deployment, task['feature_entries']) == "VERIFIED":
                detail += ". Feature entry links below passed browser verification."
            else:
                reason=deployment.get('error') or verification.get('error') or (
                    'browser verification was not run' if deployment.get('status')=='NOT_DEPLOYED'
                    else 'deployment or browser verification did not complete')
                detail += ". Feature entries are not verified; no functional URL is available. Reason: "+str(reason)[:500]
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
