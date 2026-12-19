"""Local AgentLab demo. Business logic lives in the shared application layer."""
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from html import escape
from pathlib import Path
from queue import Empty, Queue
from time import monotonic
from uuid import uuid4

from src.evaluation.validation_summary import verified
from src.application import group_tasks, human_requests, messaging, runs, scenarios, local_files
from src.application.assistant import create_assistant, resume_assistant
from src.application.chat import delete_chat, list_recent_sessions
from src.application.workspace import pending_code, read_preview, workspace_view
from src.orchestration.activity import ActivityEvent, activity, observe_activity
from src.orchestration.artifacts import ARTIFACT_SUFFIXES
from src.ui.live_activity import LiveActivity
from src.ui import team_panel, local_controls, report_center


_TASK_STATES = {
    "SUCCEEDED": ("Completed", "success"),
    "FAILED": ("Failed", "error"),
    "RUNNING": ("Running", "running"),
    "PREPARING": ("Preparing", "running"),
    "WAITING_HUMAN": ("Awaiting reply", "waiting"),
    "WAITING_APPROVAL": ("Awaiting approval", "waiting"),
    "UNKNOWN": ("Needs review", "waiting"),
    "CANCELLED": ("Cancelled", "neutral"),
}

_TASK_PANEL_CSS = team_panel.CSS + report_center.CSS + """
.team-members {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px 3px;margin-top:5px;}
.team-member {min-width:0;display:flex;flex-direction:column;align-items:center;gap:6px;}
.team-member b {width:30px;height:30px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#eeeaff;color:#7564ce;font-size:12px;}
.team-member:nth-child(4n+2) b {background:#e4eeff;color:#5c85bb;}
.team-member:nth-child(4n+3) b {background:#e8f5e9;color:#6b986c;}
.team-member:nth-child(4n+4) b {background:#fff0e1;color:#b48b63;}
.role-card .team-member span {font-size:10px!important;line-height:1.4!important;width:100%;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#737a90;}

/* Role configuration visual system: reset Gradio chrome only inside the modal. */
#role-dialog {background:#fff!important;padding:30px!important;border-radius:20px!important;border:1px solid #ececf4!important;}
#role-dialog .block,#role-dialog .prose,#role-dialog .styler,#role-dialog .form {background:transparent!important;border:0!important;box-shadow:none!important;}
#role-dialog .styler {--layout-gap:22px!important;--form-gap-width:14px!important;}
#role-dialog-heading {align-items:flex-start!important;gap:16px!important;}
.role-heading h2 {font-size:24px!important;font-weight:700!important;letter-spacing:-.6px;margin:0 0 7px!important;color:#202337!important;}
.role-heading p {font-size:14px;color:#85899a;margin:0;}
#role-dialog-heading button {background:#f5f5fa!important;border:0!important;border-radius:9px!important;box-shadow:none!important;color:#7d8192!important;min-height:34px!important;}
#role-source {padding:5px!important;background:#f3f3f8!important;border-radius:11px!important;}
#role-source input[type=radio] {display:none!important;}
#role-source label {border:0!important;background:transparent!important;box-shadow:none!important;color:#838698!important;font-size:13px!important;min-height:38px!important;padding:8px 14px!important;}
#role-source label:has(input:checked) {background:#fff!important;color:#6256dd!important;box-shadow:0 2px 6px #20204010!important;font-weight:600;}
#role-source label span {display:inline!important;}
.roles-caption {display:flex;justify-content:space-between;font-size:11px;letter-spacing:1px;color:#898d9f;margin:3px 0 12px;}
.roles-caption span {letter-spacing:0;color:#a0a4b2;}
.roles-roster {border:1px solid #ececf4;border-radius:12px;overflow:hidden;}
.roster-row {display:flex;align-items:center;gap:14px;padding:15px 17px;border-bottom:1px solid #f0f0f6;}
.roster-row:last-child {border-bottom:0;}
.roster-avatar {width:36px;height:36px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:14px;color:#6256b4;flex-shrink:0;}
.roster-row strong {font-size:14px;color:#33364b;}
.roster-row span {margin-left:auto;color:#8d91a2;font-size:12px;}
#role-dialog-note {padding-top:4px!important;color:#999cad!important;font-size:12px!important;}
#role-dialog-footer {justify-content:flex-end!important;border-top:1px solid #eeeef5;padding-top:18px!important;gap:10px!important;}
#role-dialog button {border-radius:9px!important;min-height:40px!important;font-size:13px!important;box-shadow:none!important;}
#role-dialog-footer button {flex-grow:0!important;}
.role-card {background:#fff!important;border:1px solid #e9e8f3!important;padding:17px!important;gap:8px!important;box-shadow:0 3px 14px #504b8c06;}
.role-card strong {font-size:17px!important;letter-spacing:-.3px;}
.role-card small {font-size:9px!important;letter-spacing:1.3px!important;}
.team-avatars {display:flex;gap:6px;margin:3px 0;}
.team-avatars b {width:28px;height:28px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;background:#eeeaff;color:#7564ce;font-size:12px;}
.team-avatars b:nth-child(2) {background:#e4eeff;color:#5c85bb;}
.team-avatars b:nth-child(3) {background:#e8f5e9;color:#6b986c;}
.team-avatars b:nth-child(4) {background:#fff0e1;color:#b48b63;}
.team-tags {font-size:11px!important;}
@media(max-width:600px){.roster-row span{max-width:45%;text-align:right;font-size:11px;}#role-dialog{padding:20px!important;}}

#role-dialog {position:fixed!important; inset:50% auto auto 50%!important;transform:translate(-50%,-50%);width:min(720px,92vw)!important;max-height:88vh;overflow-y:auto;z-index:1000;background:var(--background-fill-primary);padding:26px;border:1px solid #e1e4ee;border-radius:18px;box-shadow:0 0 0 100vmax #17203b66,0 22px 70px #17203b33;}
#role-dialog #role-dialog {position:static!important;inset:auto!important;transform:none!important;width:100%!important;max-height:none!important;overflow:visible!important;padding:0!important;border:0!important;border-radius:0!important;box-shadow:none!important;}
#role-dialog .styler {--layout-gap:14px!important;--form-gap-width:12px!important;}
#role-source .wrap {display:flex;gap:6px;}
#role-source label {flex:1;justify-content:center;border-radius:8px;}
.role-card {padding:16px;border:1px solid #e4e6f0;border-radius:12px;background:linear-gradient(135deg,#f4f2ff,#fafbff);display:flex;flex-direction:column;gap:7px;}
.role-card small {font-size:10px;letter-spacing:1px;color:#76758d;}
.role-card strong {font-size:16px;color:#25273e;}
.role-card span {font-size:12px;color:#787e91;line-height:1.6;}
#configure-roles {border:1px solid #dddced;border-radius:9px;}
.role-preview details {border-bottom:1px solid #eceef5;padding:12px 4px;}
.role-preview summary {cursor:pointer;display:flex;gap:12px;align-items:center;}
.role-avatar {display:inline-flex;border-radius:50%;background:#eeeaff;color:#685ce8;width:34px;height:34px;align-items:center;justify-content:center;font-weight:700;}
.role-preview small {color:#7c8095;margin-left:auto;}
.role-preview p {white-space:pre-wrap;color:#62697c;margin:12px 0 4px 46px;}
#role-dialog-note {color:#81869a;font-size:12px;}

.gradio-container {
    --agentlab-line: var(--border-color-primary);
    --agentlab-surface: var(--block-background-fill);
    max-width: 1660px !important;
}
.agentlab-brand {
    padding: 12px 0 16px;
    border-bottom: 1px solid var(--agentlab-line);
    color: var(--body-text-color);
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.035em;
}
#agentlab-layout { align-items: flex-start; gap: 18px; }
#agentlab-sidebar, #agentlab-task-pane {
    padding: 14px;
    border: 1px solid var(--agentlab-line);
    border-radius: 14px;
    background: var(--agentlab-surface);
}
#agentlab-sidebar { gap: 12px; }
#recent-heading { margin-top: 4px; color: var(--body-text-color); font-size: 13px; }
#agentlab-conversation { min-width: 0; }
#task-chat { border: 1px solid var(--agentlab-line); border-radius: 14px; }
.team-identity {
    display: grid;
    gap: 4px;
    padding: 9px 10px;
    border-radius: 9px;
    background: var(--background-fill-secondary);
    overflow-wrap: anywhere;
}
.team-identity span { color: var(--body-text-color-subdued); font-size: 12px; }
#role-settings button, #role-upload { min-height: 36px; }
#agentlab-pending {
    padding: 12px;
    border: 1px solid var(--agentlab-line);
    border-radius: 11px;
}
#agentlab-approval-actions button { min-height: 36px; }
@media(max-width: 850px) {
    #agentlab-layout { gap: 12px; }
    #agentlab-sidebar, #agentlab-task-pane { padding: 10px; }
    #recent-conversations { max-height: 240px; }
}

.agentlab-chat-loading {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.5rem 0.75rem;
    color: var(--body-text-color);
}
.agentlab-chat-loading::before {
    content: "";
    width: 0.9rem;
    height: 0.9rem;
    border: 2px solid currentColor;
    border-right-color: transparent;
    border-radius: 50%;
    animation: agentlab-chat-spin 0.8s linear infinite;
}
@keyframes agentlab-chat-spin { to { transform: rotate(1turn); } }
@media (prefers-reduced-motion: reduce) {
    .agentlab-chat-loading::before { animation: none; }
}


#recent-conversations {
    max-height: min(60dvh, 640px);
    overflow-y: auto;
    overscroll-behavior-y: contain;
}
#recent-conversations { border: 0; scrollbar-width: thin; }
#recent-conversations [role="radiogroup"], #recent-conversations .wrap {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 4px;
}
#recent-conversations label:has(input[type="radio"]) {
    display: flex;
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
    margin: 0;
    padding: 8px 10px;
    border: 1px solid transparent;
    border-radius: 8px;
    background: transparent;
    cursor: pointer;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    line-height: 1.35;
}
#recent-conversations label:has(input[type="radio"])::before {
    content: "";
    width: 11px;
    height: 9px;
    flex: 0 0 auto;
    border: 1px solid currentColor;
    border-radius: 3px;
    opacity: .60;
}
#recent-conversations label:has(input[type="radio"]):hover,
#recent-conversations label:has(input:checked) {
    background: var(--background-fill-secondary);
}
#recent-conversations label:has(input:checked) {
    border-color: var(--color-accent);
    background: color-mix(in srgb, var(--color-accent) 10%, var(--agentlab-surface));
    color: var(--body-text-color);
    font-weight: 600;
}
#recent-conversations label:has(input:checked) > span {
    color: var(--body-text-color) !important;
}
#recent-conversations label:has(input:focus-visible) {
    outline: 2px solid var(--color-accent);
    outline-offset: -2px;
}
#recent-conversations input[type="radio"] {
    position: absolute;
    width: 1px;
    height: 1px;
    opacity: 0;
}
#recent-conversations label:has(input[type="radio"]) > :not(input) {
    min-width: 0;
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow-wrap: anywhere;
    white-space: normal;
}
#delete-recent {
    align-self: flex-end;
    flex: 0 0 auto;
    width: max-content;
    min-width: max-content;
    background: transparent;
    border-color: transparent;
    color: var(--body-text-color-subdued);
    font-size: 12px;
}
#delete-recent:hover {
    background: var(--background-fill-secondary);
    color: var(--body-text-color);
}
#chat-task-toolbar, #task-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    background: transparent !important;
}
#chat-task-toolbar {
    justify-content: space-between;
    flex-wrap: nowrap;
}
#chat-task-toolbar > * { min-width: 0; }
#task-actions {
    flex: 0 0 auto;
    justify-content: flex-end;
    margin-inline-start: auto;
    width: auto;
    min-width: max-content;
}
#task-refresh, #task-resume, #task-actions button {
    flex: 0 0 auto;
    width: max-content;
    min-width: max-content !important;
    white-space: nowrap;
    min-height: 32px;
    padding: 4px 12px;
    border-radius: 7px;
    font-size: 13px;
    font-weight: 500;
}
#task-summary { background: transparent; }
.task-state {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    color: var(--body-text-color);
    background: var(--background-fill-secondary);
}
.task-state::before {
    content: "";
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
}
.task-state--ok, .task-state--success { color: #166534; background: #dcfce7; }
.task-state--running { color: #1e40af; background: #dbeafe; }
.task-state--warn, .task-state--waiting { color: #854d0e; background: #fef3c7; }
.task-state--error { color: #991b1b; background: #fee2e2; }
#task-receipt {
    padding: 8px 10px;
    border-radius: 7px;
    background: var(--background-fill-secondary);
    color: var(--body-text-color);
    overflow-wrap: anywhere;
    font-size: 13px;
}
#task-activity {
    box-sizing: border-box;
    padding: 10px 12px;
    border: 1px solid var(--border-color-primary);
    border-radius: 10px;
    background: var(--background-fill-secondary);
}
#task-activity .activity-heading {
    margin-bottom: 4px;
    font-size: 13px;
    font-weight: 600;
    color: var(--body-text-color);
}
#task-activity .activity-idle {
    margin: 0;
    font-size: 12px;
    color: var(--body-text-color-subdued);
}
.activity-row {
    display: flex;
    align-items: baseline;
    gap: 8px;
    padding: 5px 0;
    font-size: 13px;
    overflow-wrap: anywhere;
}
.activity-state {
    flex-shrink: 0;
    padding: 2px 7px;
    border: 1px solid currentColor;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
}
.activity-state--running { color: var(--color-accent); }
.activity-state--succeeded { color: var(--body-text-color-subdued); }
.activity-state--failed { color: var(--error-text-color, #b91c1c); }
.activity-duration { margin-inline-start: auto; white-space: nowrap; color: var(--body-text-color-subdued); }
.activity-history { margin-top: 8px; border-top: 1px solid var(--border-color-primary); padding-top: 6px; }
.activity-history summary { cursor: pointer; font-size: 12px; }
.activity-history-list { max-height: 220px; overflow: auto; }
#task-chat details > summary { cursor: pointer; }
#task-chat details pre { max-height: 320px; overflow: auto; }

.team-member {position:relative;outline:none;}
.role-card .team-member .team-member-name {white-space:normal!important;overflow:visible!important;text-overflow:clip!important;overflow-wrap:anywhere;line-height:1.5!important;font-size:11px!important;}
.role-card .team-member .team-tooltip {display:none!important;position:absolute;bottom:calc(100% + 10px);left:50%;transform:translateX(-30%);width:220px!important;box-sizing:border-box;padding:13px 15px;border:1px solid #e2e3f0;border-radius:12px;background:#fff;box-shadow:0 8px 28px #29264b25;white-space:normal!important;text-align:left!important;line-height:1.6!important;font-size:12px!important;color:#747b91;z-index:1200;overflow-wrap:anywhere;pointer-events:none;}
.role-card .team-member:hover .team-tooltip,.role-card .team-member:focus .team-tooltip {display:block!important;}
.team-tooltip strong {display:block;font-size:13px!important;color:#33374c;margin:0 0 2px;}
.team-tooltip em {display:block;font-style:normal;font-size:10px;color:#9a9fb0;margin-bottom:7px;}
.team-member:nth-child(4n) .team-tooltip {transform:translateX(-70%);}

/* Compact two-column roster; avatars and titles remain paired. */
#agentlab-sidebar {min-width:270px!important;}
.team-members {grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:14px 10px!important;margin-top:8px!important;}
.team-member {flex-direction:row!important;align-items:center!important;gap:7px!important;min-width:0;}
.team-member b {width:26px!important;height:26px!important;flex:0 0 26px;}
.role-card .team-member .team-member-name {width:auto!important;min-width:0;white-space:normal!important;word-break:normal!important;overflow-wrap:normal!important;font-size:10px!important;line-height:1.5!important;}
.team-member:has(.team-member-name[data-long]) {grid-column:1 / -1;}
.team-member:nth-child(even) .team-tooltip {left:auto;right:0;transform:none!important;}

/* White, contained states for saved settings and role import. */
#role-dialog .gr-group,#role-dialog .gr-group > .styler {background:#fff!important;border:0!important;}
#role-settings,#import-role-settings {padding:0!important;border:0!important;background:#fff!important;}
#saved-team-select {padding:0!important;}
#saved-team-select > label > span {background:transparent!important;color:#777d90!important;font-size:12px!important;padding:0!important;margin-bottom:8px;}
#saved-team-select input {border:1px solid #e5e6ef!important;border-radius:9px!important;background:#fafaff!important;min-height:44px;}
.role-empty {min-height:165px;display:flex;flex-direction:column;justify-content:center;align-items:center;border:1px dashed #e1e3ef;border-radius:12px;background:#fbfbfe;margin-top:10px;text-align:center;padding:20px;box-sizing:border-box;}
.role-empty-icon {width:38px;height:38px;border-radius:12px;background:#eeebff;color:#8679df;display:flex;align-items:center;justify-content:center;font-size:22px;margin-bottom:12px;}
.role-empty strong {font-size:14px;color:#666d83;font-weight:600;}
.role-empty p {font-size:12px;color:#a0a4b4;margin:7px 0 0;}
.role-import-intro {padding:24px 20px 15px;text-align:center;border:1px dashed #dedfee;border-radius:12px;background:#fbfbfe;}
.role-import-icon {width:42px;height:42px;margin:0 auto 12px;background:#eeeaff;color:#7d6eda;border-radius:12px;font-size:26px;line-height:42px;}
.role-import-intro strong {display:block;font-size:16px;color:#41465d;}
.role-import-intro p {font-size:12px;color:#9398aa;max-width:370px;margin:8px auto 13px;line-height:1.6;}
.role-import-intro span {font-size:11px;letter-spacing:.3px;color:#8b81b4;}
#role-upload {align-self:center!important;max-width:200px!important;margin:10px auto!important;border:1px solid #dedcec!important;color:#6e60ca!important;background:#fff!important;}
#role-dialog-footer button[disabled] {opacity:.45!important;}
#role-dialog-note {font-size:11px!important;color:#a0a4b5!important;}
#role-settings .role-preview {border:1px solid #ececf4;border-radius:12px;padding:15px;margin-top:12px;}
"""


_WORKSPACE_LINK_JS = """
() => {
""" + team_panel.PLAYBACK + """
    document.addEventListener("click", (event) => {
        const link = event.target.closest?.("#task-chat a[href^='#artifact-']");
        if (!link) return;
        const input = document.querySelector("#workspace-link textarea");
        if (!input) return;
        event.preventDefault();
        const target = link.getAttribute("href").slice("#artifact-".length);
        input.value = JSON.stringify([target, Date.now()]);
        input.dispatchEvent(new Event("input", {bubbles: true}));
        document.getElementById("task-workspace")?.scrollIntoView({block: "nearest"});
    });
}
"""


_DELIVERY_BADGES = {
    "FAILED": ("Verification failed", "error"),
    "DELIVERY_READY": ("Delivery ready", "ok"),
    "VERIFICATION_PASSED": ("Verification passed", "ok"),
    "PARTIALLY_VERIFIED": ("Partially verified", "warn"),
    "EXECUTION_SUCCEEDED": ("Execution succeeded (unverified)", "warn"),
}


def _status_badge(status, can_resume, delivery_status=None):
    if status == "SUCCEEDED" and delivery_status in _DELIVERY_BADGES:
        label, tone = _DELIVERY_BADGES[delivery_status]
        title = f"{status} / {delivery_status}"
    else:
        label, tone = _TASK_STATES.get(status, (status, "neutral"))
        if can_resume and status in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
            label = "Ready to resume"
        title = status
    return (f'<span class="task-state task-state--{tone}" role="status" '
            f'title="{escape(title)}">{escape(label)}</span>')


def _present_run(history, run_id, message):
    """Replace the persisted technical summary in the displayed chat."""
    messages = list(history)
    for index in range(len(messages) - 1, -1, -1):
        entry = messages[index]
        if entry["role"] == "assistant" and _message_run_id(entry) == run_id:
            terminal=any('Task status: '+value in entry['content'] for value in ('SUCCEEDED','FAILED','CANCELLED'))
            incoming_terminal=any('Task status: '+value in message for value in ('SUCCEEDED','FAILED','CANCELLED'))
            if terminal and not incoming_terminal:return _display_history(messages)
            messages[index] = {**entry, "content": message}
            return _display_history(messages)
    return _display_history([*messages, {"role": "assistant", "content": message}])


def _message_run_id(message):
    if "_run_id" in message:
        return message["_run_id"]
    if any(marker in message['content'] for marker in ('<summary>Execution details</summary>','<summary>执行详情</summary>')):
        match=re.search(r'Run ID: ([0-9a-f]{32})',message['content'])
        return match[1] if match else None
    if message["content"].startswith(("Task status: ", "任务状态：")):
        match = re.search(r"(?m)^(?:Run ID: |运行 ID：)([0-9a-f]{32})\s*$", message["content"])
        return match[1] if match else None
    return None


def _receipt_text(status, detail):
    label = _TASK_STATES.get(status, (status.replace("_", " ").capitalize(), ""))[0]
    summary, separator, files = detail.partition(". Deliverables: ")
    if not separator:
        return f"**{label}**" + ("\n\n" + escape(detail) if detail else "")
    names = files.splitlines()[0].split(", ") if files else []
    return (f"**{label}**\n\n{escape(summary)}\n\n**Deliverables**\n\n"
            + "\n".join("- " + escape(name) for name in names))


def _display_history(history):
    display = []
    version_store=None
    for message in history:
        view = {key: value for key, value in message.items() if key not in {"_run_id","_submission_error","id","request_id","sequence","created_at","kind","run_id"}}
        if (message["role"] == "assistant" and "_run_id" not in message and _message_run_id(message)
                and not any(marker in message['content'] for marker in
                    ('<summary>Execution details</summary>','<summary>执行详情</summary>'))):
            lines = message["content"].splitlines()
            status = lines[0].split("：", 1)[-1].removeprefix("Task status: ").strip()
            view["content"] = _receipt_text(status, " ".join(lines[2:]))
        run_id = _message_run_id(message)
        if run_id and not any(marker in str(message.get("content","")) for marker in ("<summary>Execution details</summary>","<summary>执行详情</summary>")):
            waiting_prefixes = ("**Awaiting approval**", "**Waiting for input**", "**Needs review**")
            if view["content"].startswith(waiting_prefixes):
                try:
                    live = runs.get_run_status(run_id)
                    live_status = live.get("status")
                    if live_status in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                        try:
                            from src.application.conversation_presenter import task_result
                            from src.application import deployments
                            checkpoint = runs.read_run_checkpoint(run_id)
                            task = checkpoint["metadata"]["task"]
                            facts = {**live, "run_id": run_id,
                                     "deployment": deployments.status(run_id, inspect_container=False)}
                            view["content"] = task_result(
                                facts, task.get("output_files", ()), task=task, natural=False,
                                continuation=bool(checkpoint["metadata"].get("conversation_parent")),
                            )
                        except (OSError, ValueError, KeyError):
                            files = delivered_files(run_id) if live_status == "SUCCEEDED" else {}
                            detail = ("Verified. Deliverables: " + ", ".join(files)) if files else f"Run {run_id}"
                            view["content"] = _receipt_text(live_status, detail)
                except (OSError, ValueError, KeyError):
                    pass
        if run_id:
            from src.application.conversation_service import store as conversation_store
            if version_store is None:version_store=conversation_store()
            view['content']=re.sub(r'\n\n<!-- delivery-version-status -->.*?<!-- /delivery-version-status -->','',view['content'],flags=re.S)
            version=version_store.delivery_version(run_id)
            if "<!-- live-deployment -->" in view["content"] and (
                    not version or version["current_run_id"] == run_id):
                from src.application.app_controls import refresh_delivery
                view["content"] = refresh_delivery(view["content"], run_id)
            if version and version['current_run_id']!=run_id:
                from src.application.delivery_view import context,card
                resolved=context(run_id)
                zh=bool(re.search(r'[\u3400-\u9fff]',message['content'].split('<details>',1)[0]))
                if (resolved or {}).get('kind')=='application' and (resolved or {}).get('available_run_id')!=run_id:
                    view['content']=re.sub(r'\[([^\]]+)\]\(http://127\.0\.0\.1:\d+[^)]*\)',lambda m: m.group(1)+('（历史入口）' if zh else ' (historical entry)'),view['content'])
                available=(resolved or {}).get('available_run_id')
                view['content']+='\n\n<!-- delivery-version-status -->'
                view['content']+=('\n\n*历史版本：本对话中已有更新版本。*' if zh else '\n\n*Historical version — a newer source version is recorded in this chat.*')
                if available and available!=run_id and (resolved or {}).get('kind')=='application':view['content']+='\n\n'+card(run_id,'zh' if zh else 'en',inspect_container=False)
                view['content']+='<!-- /delivery-version-status -->'
        if any(marker in str(view.get("content","")) for marker in ("<summary>Execution details</summary>","<summary>执行详情</summary>")):
            display.append(view)
            continue
        if run_id:
            from src.application.app_controls import append_delivery
            view["content"] = append_delivery(view["content"], run_id)
        display.append(view)
    return display


def _is_server_template(filename, document):
    return (any(part.casefold() == "templates" for part in Path(filename).parts[:-1])
            or bool(re.search(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", document, flags=re.DOTALL)))


def delivered_files(run_id):
    if not verified(runs.get_run_status(run_id)):
        return {}
    workspace = runs.get_run_workspace(run_id)
    task = runs.read_run_checkpoint(run_id)["metadata"]["task"]
    files = {}
    for name in task["output_files"]:
        relative = Path(name)
        path = workspace / relative
        if (relative.is_absolute() or relative.drive or ".." in relative.parts
                or relative.suffix.lower() not in ARTIFACT_SUFFIXES
                or path != path.resolve() or not path.is_file()):
            continue
        files[name] = path
    return files


def _html_preview(document, filename):
    policy = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data: blob:; font-src data:; media-src data: blob:; "
        "base-uri 'none'; form-action 'none'"
    )
    # This deck structure uses .active for visibility. A cover's display:flex
    # must not override the hidden state. Apply the compatibility rules only
    # to previews that exhibit this template's CSS and navigation contract.
    if (re.search(r"\.slide\.active\s*\{[^}]*display\s*:\s*block", document)
            and re.search(r"\.title-slide\s*\{[^}]*display\s*:\s*flex", document)
            and 'id="deck"' in document and 'id="nav"' in document):
        preview_css = (
            "<style>#deck .slide.title-slide:not(.active){display:none;}"
            "@media(max-width:820px){"
            "#deck .slide{padding-top:62px;}"
            ".legend{left:18px;right:18px;display:flex;flex-wrap:wrap;gap:5px 12px;}"
            ".legend span{margin-left:0;}"
            "#deck .slide h1{font-size:1.8rem;}"
            "#deck .slide h2{font-size:1.35rem;}"
            "#deck .slide table{overflow-wrap:anywhere;}"
            "}</style>"
        )
        document = re.sub(r"</head\s*>", lambda match: preview_css + match[0],
                          document, count=1, flags=re.IGNORECASE)
    # Install the policy before parsing any generated markup.
    source = f'<meta http-equiv="Content-Security-Policy" content="{policy}">' + document
    return (
        f'<iframe title="{escape(filename, quote=True)}" sandbox="allow-scripts" '
        f'referrerpolicy="no-referrer" srcdoc="{escape(source, quote=True)}" '
        'style="display:block;width:100%;height:clamp(380px,65vh,800px);'
        'border:1px solid var(--border-color-primary);border-radius:8px"></iframe>'
    )


def preview_file(run_id, filename):
    if not filename:
        return ""
    path = delivered_files(run_id).get(filename)
    if path is None:
        raise ValueError("This file is not a deliverable of this run.")
    return read_preview(path).decode("utf-8-sig")


def _elapsed_label(seconds, *, task=False):
    if seconds is None:
        return ""
    label = "Total task time" if task else "Response time"
    return f"\n\n**{label}** · {seconds:.2f} s"


def _request_description(request):
    question = request["question"]
    match = re.match(r"是否批准执行 ([a-z_]+)？参数：(.*)", question)
    if request["kind"] == "approval" and match:
        return f"Approve {match[1]}? Parameters: {match[2]}" + question[match.end():]
    return question


def _inline_file_preview(name, path):
    limit = 16 * 1024
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        source = data[:limit].decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        # Prevent Markdown from parsing blank lines or embedded HTML in the source.
        encoded = escape(source).replace("\n", "&#10;")
        content = f"<pre><code>{encoded}</code></pre>"
        if len(data) > limit:
            content += "<p>Preview truncated. Open the workspace for the full file.</p>"
    except OSError:
        content = "<p>This file could not be previewed.</p>"
    return f"<details><summary><code>{escape(name)}</code></summary>{content}</details>"


def _immediate_acknowledgement(text):
    return ("已收到，正在理解需求并规划执行…" if re.search(r"[\u3400-\u9fff]", text or "")
            else "Received — routing your request and preparing next steps…")


def _history_latest_run(history):
    for item in reversed(history or ()):
        rid = item.get("_run_id") or _message_run_id(item)
        if rid:
            return rid
    return ""


def _attach_interaction_metrics(run_id, metrics):
    if not isinstance(metrics, dict) or not run_id:
        return metrics
    enriched = dict(metrics)
    checkpoint = {}
    try:
        checkpoint = runs.read_run_checkpoint(run_id, allow_missing=True) or {}
    except (OSError, ValueError, KeyError):
        checkpoint = {}
    try:
        from src.application.conversation_service import format_interaction_metrics, interaction_metrics, store as conversation_store
        origin = (checkpoint.get("metadata") or {}).get("group_origin") or {}
        conv_key = ("group:" + origin["conversation_id"]) if origin.get("conversation_id") else conversation_store().find_conversation_for_run(run_id)
        if conv_key:
            data = interaction_metrics(conv_key)
            enriched["interaction_summary"] = format_interaction_metrics(data)
            enriched["interaction"] = {k: v for k, v in data.items() if k != "per_turn_routing"}
    except (OSError, ValueError, KeyError):
        pass
    try:
        memory_state = checkpoint.get("memory") or {}
        retrievals = memory_state.get("retrievals") or {}
        injected = []
        seen = set()
        for rec in retrievals.values():
            if not isinstance(rec, dict) or not rec.get("injected"):
                continue
            actor = rec.get("actor_id") or ""
            for item in rec.get("items") or ():
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                key = (actor, item["id"])
                if key in seen:
                    continue
                seen.add(key)
                injected.append({
                    "actor_id": actor,
                    "source_actor_id": item.get("actor_id", actor),
                    "layer": item.get("layer", "episodic"),
                    "shared": bool(item.get("shared")),
                    "source_task_id": item.get("source_task_id", ""),
                    "id": item["id"],
                    "summary": str(item.get("summary", ""))[:240],
                })
        if injected or memory_state.get("mode") == "on":
            enriched["injected_memory_count"] = len(injected)
            enriched["injected_memories"] = injected
        from src.memory import _store as memory_store
        mstats = memory_store().stats()
        if mstats.get("exists"):
            enriched["memory_db"] = {
                "total": mstats["total"],
                "unique_lessons": mstats["unique_lessons"],
                "duplicate_rows": mstats["duplicate_rows"],
                "semantic_lessons": mstats.get("semantic_lessons", 0),
                "archived_count": mstats.get("archived_count", 0),
                "total_injections": mstats["total_injections"],
                "helped_succeeded": mstats["helped_succeeded"],
            }
    except (OSError, ValueError, KeyError):
        pass
    return enriched


def _group_history(group):
    records = messaging.list_visible_messages(group["id"], messaging.CLI_HUMAN, group["conversation_id"])
    history, active_run = [], ""
    newest_receipts = {}
    latest_request = next((item["id"] for item in reversed(records)
                           if item["kind"] == "task_request" and item["sender_id"] == messaging.CLI_HUMAN), None)
    for message in records:
        if message["kind"] == "task_receipt":
            newest_receipts[message["task_id"]] = message["id"]
    for message in records:
        text = message["content"]
        run_id = message["task_id"]
        if message["kind"] == "task_receipt":
            if newest_receipts[run_id] != message["id"]:
                continue
            status, _, detail = text.partition(" · ")
            if status == "QUEUED":
                continue
            if status in group_tasks._REPORTABLE:
                if latest_request is None or message["id"].partition(":")[0] == latest_request:
                    active_run = run_id
                if status in {"WAITING_APPROVAL", "WAITING_HUMAN", "UNKNOWN"}:
                    # A group receipt records a transition. The child run may
                    # have progressed even if the group missed its final receipt.
                    try:
                        current_status = runs.get_run_status(run_id)["status"]
                        if current_status != status:
                            status, detail = current_status, ""
                            if status == "SUCCEEDED":
                                files = delivered_files(run_id)
                                detail = "Verified. Deliverables: " + ", ".join(files) if files else "Review delivery checks."
                    except (OSError, ValueError):
                        pass
                content=_receipt_text(status, detail)
                if status in {'SUCCEEDED','FAILED','CANCELLED'}:
                    from src.application.conversation_presenter import task_result
                    from src.application import deployments
                    try:
                        checkpoint=runs.read_run_checkpoint(run_id)
                        task=checkpoint['metadata']['task']
                        facts={**runs.get_run_status(run_id),'run_id':run_id,
                               'deployment':deployments.status(run_id,inspect_container=False)}
                        content=task_result(facts,task.get('output_files',()),task=task,natural=False,
                            continuation=bool(checkpoint['metadata'].get('conversation_parent')))
                    except (OSError,ValueError,KeyError):pass
                history.append({"role": "assistant", "content": content, "_run_id": run_id})
                continue
            else:
                text = detail or text
        history.append({"role": "user" if message["sender_id"] == messaging.CLI_HUMAN else "assistant",
                        "content": text})
    return history, active_run


def build_app():
    from src.ui.local_network import configure_local_proxy_bypass
    configure_local_proxy_bypass()
    import gradio as gr

    def deployed_app(run_id, history):
        from src.application import deployments
        from src.application.app_controls import delivery_text
        from src.ui.polling import is_stale_callback, ui_state_token
        latest_in_history = _history_latest_run(history)
        if run_id and latest_in_history and is_stale_callback(
                ui_state_token('', 0, run_id), ui_state_token('', 0, latest_in_history)):
            return gr.skip(), gr.skip(), gr.Timer(value=30, active=False)
        state = deployments.automatic(run_id)
        if state['status']=='PREPARING':
            return 'Preparing the task…',gr.skip(),gr.Timer(value=5,active=True)
        from src.application.delivery_view import card
        note = card(run_id,fallback_state=state) or 'Web apps start automatically after verification.'
        from src.ui.polling import deployment_interval
        try:
            snapshot = runs.get_run_status(run_id) if run_id else {}
            task_status = snapshot.get("status")
        except runs.RunPreparing:
            return 'Preparing the task…',gr.skip(),gr.Timer(value=5,active=True)
        interval = deployment_interval(task_status, state['status']) if run_id else None
        if task_status == "SUCCEEDED" and snapshot.get("delivery_status") == "FAILED":
            note, interval = "Delivery verification failed. Review the files below.", None
        elif task_status == "SUCCEEDED" and state["status"] == "NOT_DEPLOYED":
            import os
            if os.environ.get("AGENTLAB_AUTO_DEPLOY") == "0":
                note, interval = "Automatic deployment is disabled.", None
        timer = gr.Timer(value=interval or 30, active=interval is not None)
        if task_status not in {"SUCCEEDED", "FAILED", "CANCELLED"}:
            return note, gr.skip(), timer
        return note, _display_history(history), timer

    def send(text, session_id, run_id, attachments, group, role_mode, started):
        if not (text or "").strip():
            raise gr.Error("Enter a message.")
        from src.application.uploads import authorize_uploads

        if group:
            with authorize_uploads(runs.PROJECT_ROOT, attachments or []) as grants:
                result = group_tasks.launch_auto(
                    group["id"], messaging.CLI_HUMAN, group["conversation_id"], text, uuid4().hex,
                    on_started=started, attachments=grants,
                )
            if result.get("status") == "ROUTE_UNAVAILABLE":
                raise gr.Error(result.get("content") or result.get("error") or "Route unavailable.")
            messages, latest_run = _group_history(group)
            return messages, "", result.get("run_id") or latest_run, "", recent_choices("team:" + group["id"])
        if role_mode == "Custom roles":
            raise ValueError("Choose saved settings or import a role file before sending.")
        session_id = (session_id or "").strip()
        session = resume_assistant(session_id) if session_id else create_assistant()
        latest = []
        def task_started(new_id):
            latest.append(new_id)
            started(new_id)
        session.on_task_started = task_started

        def research_activity(event):
            label = "Searching the web" if event["tool"] == "web_search" else "Retrieving a source"
            key = ("chat_research", event["index"])
            if event["phase"] == "start":
                activity(label, key=key, state="running", priority=30)
            else:
                result = event["result"]
                activity(label, key=key, state="succeeded" if result["success"] else "failed",
                         elapsed=result.get("elapsed"))

        session.on_research_event = research_activity
        with authorize_uploads(runs.PROJECT_ROOT, attachments or []) as grants:
            session.reply(text, attachments=grants)
        return (session.history(), session.session_id, latest[-1] if latest else run_id, "",
                recent_choices(session.session_id))

    def recent_choices(selected=None):
        entries = list_recent_sessions(limit=None, include_timestamp=True)
        for group in scenarios.list_groups():
            title = group["title"] or group["name"] + " · " + group["id"][:6]
            label = title[:72] + ("…" if len(title) > 72 else "")
            entries.append((label, "team:" + group["id"], group["updated_at"]))
        count = Counter(title for title, _, _ in entries)
        choices = [
            (f"{title} · {datetime.fromtimestamp(updated / 1_000_000_000):%b %d %H:%M}"
             if count[title] > 1 else title, identity)
            for title, identity, updated in sorted(entries, key=lambda row: row[2], reverse=True)
        ]
        return gr.Radio(choices=choices, value=selected if selected in dict(choices).values() else None,
                        show_label=False, container=False)

    def role_choices():
        groups = scenarios.list_groups()
        settings = {}
        for group in groups:
            settings.setdefault(group["settings_key"], group)
        labels = [
            (f'{item["name"]} · {", ".join(m for m in item["members"] if m != messaging.CLI_HUMAN)} '
             f'({key[:6]})', item["id"])
            for key, item in settings.items()
        ]
        return gr.Dropdown(choices=labels, value=None)

    def start_saved_group(source_group_id):
        if not source_group_id:
            raise ValueError("Select saved role settings first.")
        group_id, _ = scenarios.start_from_settings(source_group_id)
        return (*open_group(group_id), role_choices(), recent_choices("team:" + group_id),
                gr.Button(interactive=False), gr.update(visible=False))

    def open_group(group_id):
        group = next((item for item in scenarios.list_groups() if item["id"] == group_id), None)
        if not group:
            if group_id:
                raise ValueError("Scenario team could not be opened.")
            return [], "", "", "", None, gr.HTML(value='<div class="role-card"><small>CURRENT TEAM</small><strong>Default team</strong><span>4 agents · Default roles</span><div class="team-members"><div tabindex="0" class="team-member"><b>P</b><span class="team-member-name">Planner</span><span class="team-tooltip"><strong>Planner</strong><em>supervisor</em>Plans tasks, coordinates agents and manages dependencies.</span></div><div tabindex="0" class="team-member"><b>R</b><span class="team-member-name">Researcher</span><span class="team-tooltip"><strong>Researcher</strong><em>researcher</em>Investigates the task and gathers relevant evidence.</span></div><div tabindex="0" class="team-member"><b>C</b><span class="team-member-name">Coder</span><span class="team-tooltip"><strong>Coder</strong><em>coder</em>Creates and improves code and deliverables using permitted tools.</span></div><div tabindex="0" class="team-member"><b>V</b><span class="team-member-name">Verifier</span><span class="team-tooltip"><strong>Verifier</strong><em>verifier</em>Independently checks deliverables against acceptance criteria.</span></div></div></div>', visible=True), gr.Radio(value="Default roles", interactive=True)
        messages, run_id = _group_history(group)
        from src.ui.role_preview import render_team_members
        members = [m for m in group["members"] if m != messaging.CLI_HUMAN]
        profiles = runs.read_run_checkpoint(group_id)["metadata"].get("scenario_roles", {})
        header = gr.HTML(value=f'<div class="team-identity role-card"><small>CURRENT TEAM</small><strong>{escape(group["name"])}</strong>'
                         f'<span>{len(members)} agents · Custom roles</span>' + render_team_members(members, profiles) + '</div>', visible=True)
        return messages, "", run_id, "", group, header, gr.Radio(value="Custom roles", interactive=False)

    def import_group(upload):
        if not upload:
            raise ValueError("Choose a role Markdown or team JSON file.")
        suffix = Path(upload).suffix.lower()
        if suffix not in {".md", ".json"}:
            raise ValueError("Only role Markdown and team JSON are supported.")
        group_id, _ = scenarios.create_group(**({"roles_file": upload} if suffix == ".md" else {"config": upload}))
        return (*open_group(group_id), role_choices(), recent_choices("team:" + group_id),
                gr.Button(interactive=False), gr.update(visible=False))

    def open_recent(selected):
        if not selected:
            return [gr.skip()] * 8
        if selected.startswith("team:"):
            return (*open_group(selected.removeprefix("team:")), gr.Button(interactive=False))
        messages, latest = load_chat(selected)
        return messages, selected, latest, "", None, gr.HTML(value='<div class="role-card"><small>CURRENT TEAM</small><strong>Default team</strong><span>4 agents · Default roles</span><div class="team-members"><div tabindex="0" class="team-member"><b>P</b><span class="team-member-name">Planner</span><span class="team-tooltip"><strong>Planner</strong><em>supervisor</em>Plans tasks, coordinates agents and manages dependencies.</span></div><div tabindex="0" class="team-member"><b>R</b><span class="team-member-name">Researcher</span><span class="team-tooltip"><strong>Researcher</strong><em>researcher</em>Investigates the task and gathers relevant evidence.</span></div><div tabindex="0" class="team-member"><b>C</b><span class="team-member-name">Coder</span><span class="team-tooltip"><strong>Coder</strong><em>coder</em>Creates and improves code and deliverables using permitted tools.</span></div><div tabindex="0" class="team-member"><b>V</b><span class="team-member-name">Verifier</span><span class="team-tooltip"><strong>Verifier</strong><em>verifier</em>Independently checks deliverables against acceptance criteria.</span></div></div></div>', visible=True), gr.Radio(
            value="Default roles", interactive=True), gr.Button(interactive=True)

    def load_chat(session_id):
        session = resume_assistant((session_id or "").strip())
        history = session.history()
        latest = session.latest_run_id()
        if latest is None:
            for message in reversed(history):
                if message["role"] != "assistant":
                    continue
                match = re.search(r"(?m)^(?:Run ID: |运行 ID：)([0-9a-f]{32})\s*$", message["content"])
                if match:
                    latest = match[1]
                    break
        return history, latest or ""

    def request_fields(run_id, records, selected=None):
        if selected not in {record["id"] for record in records}:
            selected = records[0]["id"] if records else None
        request = next((r for r in records if r["id"] == selected), None)
        choices, entry, _ = pending_code(run_id, request, load_content=False)
        asking = bool(request and request["kind"] == "clarification")
        approval = bool(request and request["kind"] == "approval")
        labels = [(f"{r['requesting_agent_id']} · {r.get('action_name') or 'Clarification'}", r["id"])
                  for r in records]
        can_reuse_tests = bool(approval and request and request.get("action_name") == "run_python")
        return (request or {}, gr.Dropdown(choices=labels, value=selected, visible=len(labels) > 1),
                gr.Textbox(value=_request_description(request) if request else "", visible=bool(request)),
                gr.Accordion(visible=bool(choices), open=False),
                gr.Dropdown(choices=choices, value=entry, visible=bool(choices)),
                gr.Code(value=""), gr.Group(visible=bool(records)),
                gr.Textbox(value="", visible=asking), gr.Accordion(visible=approval, open=False),
                "", gr.Row(visible=approval),
                gr.Checkbox(value=False, visible=can_reuse_tests), gr.Button(visible=asking))

    def select_request(run_id, selected):
        run_id = (run_id or "").strip()
        records = human_requests.list_requests(run_id) if run_id else []
        return request_fields(run_id, records, selected)

    def select_code(run_id, selected, filename):
        if not filename or not selected or not run_id:
            return ""
        records = human_requests.list_requests(run_id.strip())
        request = next((r for r in records if r["id"] == selected), None)
        return pending_code(run_id.strip(), request, filename)[2]

    def update_workspace(run_id, selected=None, *, open_panel=False):
        run_id = (run_id or "").strip()
        choices, current, content, note = workspace_view(run_id, selected)
        selection = json.loads(current) if current else None
        filename = selection[-1] if selection else ""
        suffix = Path(filename).suffix.lower()
        verified_html = selection and selection[1] == "Verified" and suffix == ".html" and not note
        template = verified_html and _is_server_template(filename, content)
        page = _html_preview(content, filename) if verified_html and not template else ""
        workspace_message = note or ("This server template is shown as source. Run the application to see the rendered page."
                                     if template else "")
        language = {".py": "python", ".md": "markdown", ".css": "css", ".js": "javascript"}.get(suffix)
        if suffix == ".html":
            language = "html"
        panel = gr.Accordion(visible=bool(run_id), open=True) if open_panel else gr.Accordion(visible=bool(run_id))
        return (panel,
                gr.Dropdown(choices=choices, value=current, visible=bool(choices)),
                gr.HTML(value=page, visible=bool(page), container=False),
                gr.Accordion(label="Source and download" if page else "File content",
                             visible=bool(current) and not note, open=not bool(page)),
                gr.Code(value=content, language=language),
                gr.Markdown(value=workspace_message, visible=bool(workspace_message)))

    def local_file_buttons(run_id, selected):
        available, can_reveal = local_files.availability(run_id, selected)
        return gr.Row(visible=available), gr.Button(interactive=can_reveal)

    def open_output_folder(run_id, request: gr.Request):
        try:
            return local_files.reveal_delivery(run_id, client_host=getattr(request.client, "host", None), folder=True)
        except (OSError, ValueError) as exc:
            raise gr.Error(str(exc)) from exc

    def reveal_selected_file(run_id, selected, request: gr.Request):
        try:
            return local_files.reveal_delivery(run_id, selected, client_host=getattr(request.client, "host", None))
        except (OSError, ValueError) as exc:
            raise gr.Error(str(exc)) from exc

    def open_artifact(run_id, payload, history):
        from urllib.parse import unquote

        try:
            target, _ = json.loads(payload)
            target_run, name = json.loads(unquote(target))
        except (TypeError, ValueError):
            return [gr.skip()] * 6
        owned={_message_run_id(m) for m in history}
        if not isinstance(name, str) or target_run not in owned | {run_id}:
            return [gr.skip()] * 6
        key = json.dumps([target_run, "Verified", "", "", name], ensure_ascii=False)
        return update_workspace(target_run, key, open_panel=True)

    def refresh(run_id, history, receipt=""):
        run_id = (run_id or "").strip()
        title = next((m["content"] for m in history
                      if m["role"] == "user" and isinstance(m["content"], str) and m["content"].strip()), "")
        title = " ".join(title.split())
        heading = gr.Accordion(label=(title[:48] + ("…" if len(title) > 48 else "")) or "New chat")
        receipt_update = gr.HTML(value=f'<span role="status">{escape(receipt)}</span>', visible=bool(receipt))
        if not run_id:
            return (_display_history(history), gr.HTML(value="", visible=False), [], "", {}, gr.Markdown(visible=True), gr.Column(visible=False),
                    gr.Button(visible=False), gr.Button(visible=False), receipt_update, gr.Row(visible=False), heading, *request_fields("", []))
        try:snapshot = runs.get_run_status(run_id)
        except runs.RunPreparing:
            state='FAILED' if history and history[-1].get('_submission_error') else 'PREPARING'
            return (_display_history(history),gr.HTML(value=_status_badge(state,False),visible=True),
                    [],str(runs.get_run_workspace(run_id)),{},gr.Markdown(visible=False),gr.Column(visible=True),
                    gr.Button(visible=False),gr.Button(visible=(state=='PREPARING')),receipt_update,gr.Row(visible=True),heading,*request_fields('',[]))
        nodes = [[node["id"], node.get("assigned_agent_id"),
                  _TASK_STATES.get(node["status"], (node["status"].replace("_", " ").capitalize(), ""))[0],
                  node.get("attempt_count", 0)] for node in snapshot["subtasks"]]
        files = delivered_files(run_id)
        records = human_requests.list_requests(run_id)
        fields = request_fields(run_id, records)
        status_text = snapshot["status"]
        label = _TASK_STATES.get(status_text, (status_text, "neutral"))[0]
        message = f"**{label}**"
        if status_text in {'SUCCEEDED','FAILED','CANCELLED'}:
            from src.application.conversation_presenter import task_result
            from src.application import deployments
            saved=runs.read_run_checkpoint(run_id)
            task=saved['metadata']['task']
            message=task_result({**snapshot,'run_id':run_id,
                'deployment':deployments.status(run_id,inspect_container=False)},
                task.get('output_files',()),task=task,natural=False)
        elif records:
            message += "\n\nRespond to the request in the side panel to continue."
        elif status_text in {"WAITING_HUMAN", "WAITING_APPROVAL"}:
            message += "\n\nDecision saved. Resume from the side panel."
        metrics = _attach_interaction_metrics(run_id, runs.get_run_metrics(run_id))
        if isinstance(snapshot.get("validation_summary"), dict):
            vs = snapshot["validation_summary"]
            metrics = {
                **metrics,
                "delivery_status": vs.get("delivery_status"),
                "task_type": vs.get("task_type"),
                "verification_layers": {
                    name: info.get("status")
                    for name, info in (vs.get("layers") or {}).items()
                    if isinstance(info, dict)
                },
                "verification_gaps": vs.get("verification_gaps") or [],
            }
        message += _elapsed_label(metrics["total_elapsed_seconds"], task=True)
        if snapshot.get("error"):
            message += "\n\n" + snapshot["error"]
        can_resume = (snapshot["can_resume"] and not records
                      and snapshot["status"] not in {"SUCCEEDED", "FAILED", "CANCELLED"})
        can_pause = snapshot["status"] in {"RUNNING", "PENDING", "PREPARING"}
        return (_present_run(history, run_id, message),
                gr.HTML(value=_status_badge(status_text, can_resume, snapshot.get("delivery_status")), visible=True),
                nodes, snapshot["workspace"], metrics,
                gr.Markdown(visible=False), gr.Column(visible=True),
                gr.Button(visible=can_resume), gr.Button(visible=can_pause), receipt_update, gr.Row(visible=True), heading, *fields)

    def decide(run_id, request_id, text, reason, reuse_safe_tests_flag, session_id, history, *, decision, notify):
        if not request_id:
            raise ValueError("Select a request first.")
        run_id = run_id.strip()
        session_id = (session_id or "").strip()
        history = resume_assistant(session_id).history() if session_id else history
        if decision == "Answer":
            record = human_requests.answer_request(run_id, request_id, text)
        elif decision in {"Approve", "Reject"}:
            record = human_requests.decide_approval(
                run_id, request_id, "approve" if decision == "Approve" else "reject",
                (reason or "").strip() or None if decision == "Reject" else None,
                reuse_safe_tests=bool(reuse_safe_tests_flag) if decision == "Approve" else False)
        else:
            raise ValueError("Select a valid action.")
        label = {"APPROVED": "Approved", "REJECTED": "Rejected", "ANSWERED": "Answer saved"}[record["status"]]
        if decision == "Approve" and reuse_safe_tests_flag:
            label += " (safe read-only re-runs enabled for this task)"
        notify(f"{label}. Resuming task…")
        receipt = f"{label}. Execution resumed."
        try:
            runs.resume_run(run_id)
        except (OSError, ValueError) as exc:
            receipt = f"{label}. Resume failed: {exc}"
        return refresh(run_id, history, receipt)

    def resume(run_id, history):
        runs.resume_run(run_id.strip())
        return refresh(run_id, history)

    def pause_task(run_id):
        run_id = (run_id or "").strip()
        if not run_id:
            return gr.HTML(value='<span role="status">No active run to pause.</span>', visible=True)
        from src.application.conversation_service import request_pause_run
        request_pause_run(run_id)
        return gr.HTML(
            value='<span role="status">Pause requested — task will stop safely at the next step boundary. Click Resume to continue later.</span>',
            visible=True,
        )

    def handle_errors(callback):
        def invoke(*args):
            try:
                return callback(*args)
            except (OSError, ValueError) as exc:
                raise gr.Error(str(exc)) from exc
        return invoke

    def stream_activity(callback, output_count, *, show_chat=False, decision_progress=False):
        def stream(*args):
            if show_chat:
                text, session_id, run_id, attachments, group, role_mode, history = args
                if not (text or "").strip():
                    raise gr.Error("Enter a message.")
                if group:
                    history, _ = _group_history(group)
                elif not session_id:
                    # Publish the chat identity before the long-running worker:
                    # an in-flight progress question must join this same chat.
                    from src.application.chat import allocate_chat
                    session_id=allocate_chat()
                pending = [*(history or []),
                           {"role": "user", "content": text.strip()},
                           {"role": "assistant", "content": _immediate_acknowledgement(text), "kind": "acknowledgement"}]
                args = (text, session_id, run_id, attachments, group, role_mode)
            started_at = monotonic()
            loading_text = "Preparing a response" if show_chat else "Resuming the task"
            feed = LiveActivity()

            def loading():
                label = escape(feed.chat_label(loading_text))
                return gr.HTML(value=f'<div class="agentlab-chat-loading" role="status">{label}</div>',
                               visible=True)

            idle = gr.HTML(value="", visible=False)
            updates = Queue()
            active_run = None if show_chat else args[0]

            def submission_status(*,failed=False,finished=False):
                if not show_chat:return ()
                if finished:return (gr.skip(), gr.Button(visible=False), gr.skip())
                state='FAILED' if failed else 'RUNNING' if active_run else 'PREPARING'
                show_stop = (not failed) and bool(active_run)
                return (gr.HTML(value=_status_badge(state,False),visible=True),
                        gr.Button(visible=show_stop),
                        gr.Row(visible=True))

            def execute():
                with observe_activity(updates.put):
                    from src.application.conversation_service import observe_stream
                    with observe_stream(lambda chunk: updates.put(("chunk", chunk))):
                        if show_chat:
                            return callback(*args, lambda new_id: updates.put(("run", new_id)))
                        if decision_progress:
                            return callback(*args, notify=lambda message: updates.put(("receipt", message)))
                        return callback(*args)

            unchanged = [gr.skip()] * output_count
            initial = unchanged.copy()
            run_history = [] if show_chat else (args[-1] if args and isinstance(args[-1], list) else [])
            resume_header = "Decision saved. Resuming execution…" if decision_progress else "Resuming execution…"
            if show_chat:
                initial[1] = session_id
                initial[3] = ""
                initial[5] = _display_history(pending)
                if group:
                    initial[2] = ""
            elif decision_progress:
                initial[run_outputs.index(chat)] = _present_run(run_history, active_run, resume_header)
                initial[run_outputs.index(receipt)] = gr.HTML(
                    value='<span role="status">Saving decision…</span>', visible=True)
                initial[run_outputs.index(pending_panel)] = gr.Group(visible=False)
                initial[run_outputs.index(status)] = gr.HTML(value=_status_badge("RUNNING", False), visible=True)
                initial[run_outputs.index(resume_button)] = gr.Button(visible=False)
                initial[run_outputs.index(stop_button)] = gr.Button(visible=bool(active_run))
            elif active_run:
                initial[run_outputs.index(chat)] = _present_run(run_history, active_run, resume_header)
                initial[run_outputs.index(status)] = gr.HTML(value=_status_badge("RUNNING", False), visible=True)
                initial[run_outputs.index(resume_button)] = gr.Button(visible=False)
                initial[run_outputs.index(stop_button)] = gr.Button(visible=True)
            yield (*initial, feed.render(running=True, fallback=loading_text), gr.Timer(active=bool(active_run)), loading(),*submission_status())
            streamed_chunks = []
            with ThreadPoolExecutor(max_workers=1) as worker:
                result = worker.submit(execute)
                while not result.done() or not updates.empty():
                    try:
                        event = updates.get(timeout=0.25)
                    except Empty:
                        continue
                    if isinstance(event, tuple):
                        kind, value = event
                        bound = [*unchanged]
                        if kind == "run":
                            active_run = value
                            bound[2] = active_run
                        elif kind == "chunk":
                            streamed_chunks.append(value)
                            for _ in range(16):
                                try:
                                    nxt = updates.get_nowait()
                                except Empty:
                                    break
                                if isinstance(nxt, tuple) and nxt[0] == "chunk":
                                    streamed_chunks.append(nxt[1])
                                else:
                                    updates.put(nxt)
                                    break
                            if show_chat:
                                live_history = [*pending[:-1], {"role": "assistant", "content": "".join(streamed_chunks)}]
                                bound[5] = _display_history(live_history)
                            elif active_run:
                                bound[run_outputs.index(chat)] = _present_run(run_history, active_run, "".join(streamed_chunks))
                        else:
                            resume_header = value
                            bound[run_outputs.index(receipt)] = gr.HTML(
                                value=f'<span role="status">{escape(value)}</span>', visible=True)
                            if active_run and not streamed_chunks:
                                bound[run_outputs.index(chat)] = _present_run(
                                    run_history, active_run, feed.chat_progress_markdown(resume_header))
                        yield (*bound, feed.render(running=True, fallback=loading_text),
                               gr.Timer(active=bool(active_run)), loading(),*submission_status())
                    elif feed.add(event):
                        bound = [*unchanged]
                        if show_chat and not streamed_chunks:
                            progress_text = feed.chat_progress_markdown(_immediate_acknowledgement(text))
                            live_history = [*pending[:-1], {"role": "assistant", "content": progress_text, "kind": "acknowledgement"}]
                            bound[5] = _display_history(live_history)
                        elif not show_chat and active_run and not streamed_chunks:
                            bound[run_outputs.index(chat)] = _present_run(
                                run_history, active_run, feed.chat_progress_markdown(resume_header))
                        yield (*bound, feed.render(running=True, fallback=loading_text), gr.skip(), loading(),*submission_status())
                try:
                    outputs = result.result()
                except (OSError, ValueError) as exc:
                    if show_chat:
                        failure_history = [*pending, {
                            "role": "assistant",
                            "content": "Request failed: " + str(exc),
                            "_submission_error": True,
                        }]
                        # Keep the error through the chained refresh, which reads history state.
                        failed = (failure_history, *unchanged[1:3], text, unchanged[4],
                                  _display_history(failure_history))
                    elif decision_progress:
                        failed = refresh(args[0], args[-1], "Could not save the decision. " + str(exc))
                    else:
                        failed = unchanged
                    feed.add(ActivityEvent("Request failed", state="failed"))
                    yield (*failed, feed.render(), gr.Timer(active=False), idle,*submission_status(failed=True))
                    return
                if show_chat:
                    if not active_run:
                        messages, *rest = outputs
                        last = messages[-1]
                        duration = _elapsed_label(monotonic() - started_at)
                        messages = [*messages[:-1], {**last, "content": last["content"] + duration}]
                        outputs = (messages, *rest)
                    outputs = (*outputs, _display_history(outputs[0]))
                yield (*outputs, feed.render(), gr.Timer(active=False), idle,*submission_status(finished=True))
        return stream

    def clear_activity():
        return LiveActivity().render()

    with gr.Blocks(title="AgentLab", analytics_enabled=False) as demo:
        gr.HTML('<div class="agentlab-brand" role="heading" aria-level="1">AgentLab</div>', container=False)
        report_center.add_library(gr)
        with gr.Row(elem_id="agentlab-layout"):
            with gr.Column(scale=1, min_width=220, elem_id="agentlab-sidebar"):
                new_chat = gr.Button("New chat", variant="primary")
                group_state = gr.State()
                team_header = gr.HTML(value='<div class="role-card"><small>CURRENT TEAM</small><strong>Default team</strong><span>4 agents · Default roles</span><div class="team-members"><div tabindex="0" class="team-member"><b>P</b><span class="team-member-name">Planner</span><span class="team-tooltip"><strong>Planner</strong><em>supervisor</em>Plans tasks, coordinates agents and manages dependencies.</span></div><div tabindex="0" class="team-member"><b>R</b><span class="team-member-name">Researcher</span><span class="team-tooltip"><strong>Researcher</strong><em>researcher</em>Investigates the task and gathers relevant evidence.</span></div><div tabindex="0" class="team-member"><b>C</b><span class="team-member-name">Coder</span><span class="team-tooltip"><strong>Coder</strong><em>coder</em>Creates and improves code and deliverables using permitted tools.</span></div><div tabindex="0" class="team-member"><b>V</b><span class="team-member-name">Verifier</span><span class="team-tooltip"><strong>Verifier</strong><em>verifier</em>Independently checks deliverables against acceptance criteria.</span></div></div></div>', visible=True)
                configure_roles = gr.Button("Configure roles", size="sm", elem_id="configure-roles")
                with gr.Group(visible=False, elem_id="role-dialog") as role_panel:
                    with gr.Row(elem_id="role-dialog-heading"):
                        gr.HTML('<div class="role-heading"><h2>Role Initialization</h2><p>Build the team for your next conversation.</p></div>')
                        close_roles = gr.Button("✕", size="sm", scale=0, min_width=40)
                    role_source = gr.Radio(["Default roles", "Saved settings", "Import file"], value="Default roles",
                                           show_label=False, elem_id="role-source")
                    role_mode = gr.Radio(["Default roles", "Custom roles"], value="Default roles", visible=False)
                    default_preview = gr.HTML('<div class="roles-caption">DEFAULT TEAM <span>4 agents</span></div><div class="roles-roster"><div class="roster-row"><b class="roster-avatar" style="background:#eee9ff">P</b><strong>Planner</strong><span>Plans and coordinates</span></div><div class="roster-row"><b class="roster-avatar" style="background:#e5efff">R</b><strong>Researcher</strong><span>Investigates and gathers evidence</span></div><div class="roster-row"><b class="roster-avatar" style="background:#e8f5e9">C</b><strong>Coder</strong><span>Builds and improves the solution</span></div><div class="roster-row"><b class="roster-avatar" style="background:#fff0e1">V</b><strong>Verifier</strong><span>Independently checks deliverables</span></div></div>')
                    with gr.Group(visible=False, elem_id="role-settings") as custom_settings:
                        teams = gr.Dropdown(label="Choose a saved team", choices=[], interactive=True, elem_id="saved-team-select")
                        saved_preview = gr.HTML(value='<div class="role-empty"><div class="role-empty-icon">◉</div><strong>Your team preview appears here</strong><p>Select a saved team to review its roles before starting.</p></div>', elem_id="saved-team-preview")
                    with gr.Group(visible=False, elem_id="import-role-settings") as import_settings:
                        gr.HTML('<div class="role-import-intro"><div class="role-import-icon">↑</div><strong>Bring your own team</strong><p>Choose a role definition file. Preview the recognized agents before creating a chat.</p><span>Markdown .md &nbsp; / &nbsp; JSON .json</span></div>')
                        role_upload = gr.UploadButton("Choose role file", file_types=[".md", ".json"],
                                                      type="filepath", elem_id="role-upload", size="sm")
                        role_notice = gr.Markdown(visible=False)
                        import_preview = gr.HTML(visible=False)
                    gr.Markdown("Applies to a new chat only. Existing conversations keep their roles.", elem_id="role-dialog-note")
                    with gr.Row(elem_id="role-dialog-footer"):
                        cancel_roles = gr.Button("Cancel", scale=0, min_width=95)
                        default_start = gr.Button("Start new chat", variant="primary", scale=0, min_width=160)
                        start_team = gr.Button("Start new chat", variant="primary", scale=0, min_width=160, visible=False, interactive=False)
                        import_role_button = gr.Button("Start new chat", variant="primary", scale=0, min_width=160, visible=False, interactive=False)
                local_controls.add_setup(gr, demo)
                local_controls.add_applications(gr)
                gr.Markdown("**Recent chats**", elem_id="recent-heading")
                recent = gr.Radio(label="Recent chats", choices=[], interactive=True, show_label=False,
                                  container=False, elem_id="recent-conversations")
                delete_button = gr.Button("Delete selected chat", size="sm", elem_id="delete-recent")
            with gr.Column(scale=3, min_width=350, elem_id="agentlab-conversation"):
                with gr.Accordion("New chat", open=False) as conversation_heading:
                    with gr.Row():
                        session_id = gr.Textbox(label="Chat session ID")
                        load = gr.Button("Load chat", scale=0)
                with gr.Row(elem_id="chat-task-toolbar", visible=False) as chat_task_toolbar:
                    status = gr.HTML(container=False, min_width=0, visible=False, elem_id="task-status")
                    stop_button = gr.Button("Stop / Pause", size="sm", variant="stop", scale=0,
                                            visible=False, elem_id="task-stop")
                    refresh_button = gr.Button("Refresh", size="sm", variant="secondary", scale=0, elem_id="task-refresh")
                chat = gr.Chatbot(label="Chat", height="clamp(340px, 58dvh, 740px)",
                                  sanitize_html=True, elem_id="task-chat")
                chat_loading = gr.HTML(value="", visible=False, container=False)
                workspace_link = gr.Textbox(visible="hidden", elem_id="workspace-link", show_label=False, lines=2)
                history = gr.State([])
                prompt = gr.Textbox(label="Message", placeholder="Example: Summarize sales by category and save report.md")
                attachments = gr.File(label="Attachments", file_count="multiple",
                                      file_types=[".txt", ".md"], type="filepath", interactive=True, visible=False)
                with gr.Row():
                    upload_button = gr.UploadButton("Upload files", file_count="multiple", file_types=[".txt", ".md"], scale=1)
                    send_button = gr.Button("Send", variant="primary", scale=1)
                def append_uploads(selected, current):
                    values = [*(current or []), *(selected or [])]
                    if len(values) > 8:
                        raise gr.Error("Attach up to 8 files per message.")
                    return gr.update(value=values or None, visible=bool(values))
                upload_button.upload(append_uploads, [upload_button, attachments], attachments, api_visibility="private")
                attachments.change(lambda files: gr.update(visible=bool(files)), attachments, attachments,
                                  api_visibility="private")
                report_center.add_transcript(gr, group_state, session_id, history)
            with gr.Column(scale=2, min_width=260, elem_id="agentlab-task-pane"):
                gr.Markdown("### Current task")
                activity_log = gr.HTML(value=LiveActivity().render(), container=False, elem_id="task-activity")
                empty = gr.Markdown("Start a task in chat to see its progress and results.")
                run_id = gr.State("")
                with gr.Column(visible=False, elem_id="task-summary") as active:
                    with gr.Row(elem_id="task-actions"):
                        resume_button = gr.Button("Resume", size="sm", variant="primary", scale=0,
                                                  visible=False, elem_id="task-resume")
                    with gr.Group(visible=False, elem_id="agentlab-pending") as pending_panel:
                        gr.Markdown("#### Pending requests")
                        request_id = gr.Dropdown(label="Select a request", interactive=True, visible=False)
                        request_question = gr.Textbox(label="Request and review findings", interactive=False,
                                                      lines=2, max_lines=8, visible=False)
                        with gr.Row(visible=False, elem_id="agentlab-approval-actions") as approval_actions:
                            approve_button = gr.Button("Approve", variant="primary")
                            reject_button = gr.Button("Reject", variant="secondary")
                        reuse_safe_tests = gr.Checkbox(
                            label="Allow safe read-only test re-runs in this task without re-approving (no network, no new AST risks)",
                            value=False,
                            visible=False,
                            elem_id="agentlab-reuse-safe-tests",
                        )
                        response = gr.Textbox(label="Your answer", visible=False)
                        save = gr.Button("Submit answer", variant="primary", visible=False)
                        with gr.Accordion("Add a reason (optional)", open=False, visible=False) as reason_panel:
                            reason = gr.Textbox(label="Reason for rejection")
                        with gr.Accordion("Review code", open=False, visible=False) as code_panel:
                            pending_file = gr.Dropdown(label="Code to run", interactive=True)
                            pending_preview = gr.Code(label="Approval snapshot", language="python", interactive=False)
                        with gr.Accordion("Request details", open=False):
                            requests = gr.JSON()
                    receipt = gr.HTML(visible=False, container=False, elem_id="task-receipt")
                    with gr.Accordion("Subtasks and metrics", open=False):
                        nodes = gr.Dataframe(headers=["Node", "Agent", "Status", "Attempts"], interactive=False)
                        metrics = gr.JSON()
                        workspace = gr.Textbox(label="Output directory", interactive=False)
                workspace_timer = gr.Timer(value=1.5, active=False)
                team_panel.add_team_panel(gr, run_id, history, workspace_timer)
                with gr.Accordion("Workspace", open=True, visible=False, elem_id="task-workspace") as workspace_panel:
                    deployment_notice = gr.Markdown("Application delivery will appear after verification.")
                    deployment_timer = gr.Timer(value=5, active=False)
                    workspace_note = gr.Markdown()
                    delivery_version = gr.Dropdown(label="Delivery version", interactive=True, visible=False)
                    artifact = gr.Dropdown(label="File", interactive=True, visible=False)
                    with gr.Row(visible=False) as local_file_actions:
                        open_folder_button = gr.Button("Open output folder", size="sm")
                        reveal_file_button = gr.Button("Show file in folder", size="sm", interactive=False)
                    local_file_notice = gr.Markdown(value="")
                    html_preview = gr.HTML(visible=False, container=False)
                    with gr.Accordion("File content", visible=False, open=True) as source_panel:
                        preview = gr.Code(label="File preview", lines=16, max_lines=24, interactive=False,
                                          buttons=["copy", "download"])

        run_id.change(handle_errors(deployed_app), [run_id, history], [deployment_notice, chat, deployment_timer], queue=False, api_visibility="private")
        deployment_timer.tick(handle_errors(deployed_app), [run_id, history], [deployment_notice, chat, deployment_timer], queue=False, api_visibility="private")
        history.change(handle_errors(deployed_app), [run_id, history], [deployment_notice, chat, deployment_timer], queue=False, api_visibility="private")
        chat_inputs = [prompt, session_id, run_id, attachments, group_state, role_mode]
        chat_outputs = [history, session_id, run_id, prompt, recent]
        request_outputs = [requests, request_id, request_question, code_panel, pending_file, pending_preview, pending_panel,
                           response, reason_panel, reason, approval_actions, reuse_safe_tests, save]
        run_outputs = [chat, status, nodes, workspace, metrics, empty, active, resume_button, stop_button, receipt,
                       chat_task_toolbar, conversation_heading, *request_outputs]
        file_inputs = [run_id, artifact]
        file_outputs = [workspace_panel, artifact, html_preview, source_panel, preview, workspace_note]
        def delivery_version_dropdown(current_run):
            from src.application.delivery_view import version_choices
            choices, selected = version_choices((current_run or "").strip())
            return gr.Dropdown(choices=choices, value=selected if choices else None, visible=bool(choices))

        run_id.change(delivery_version_dropdown, run_id, delivery_version, queue=False, api_visibility="private")
        delivery_version.input(lambda selected: selected or gr.skip(), delivery_version, run_id,
                               queue=False, api_visibility="private")
        run_id.change(local_file_buttons, file_inputs, [local_file_actions, reveal_file_button],
                      queue=False, api_visibility="private")
        artifact.change(local_file_buttons, file_inputs, [local_file_actions, reveal_file_button],
                        queue=False, api_visibility="private")
        run_id.change(lambda: "", outputs=local_file_notice, queue=False, api_visibility="private")
        open_folder_button.click(open_output_folder, run_id, local_file_notice,
                                 queue=False, api_visibility="private")
        reveal_file_button.click(reveal_selected_file, file_inputs, local_file_notice,
                                 queue=False, api_visibility="private")
        workspace_link.input(handle_errors(open_artifact), [run_id, workspace_link, chat], file_outputs,
                             queue=False, api_visibility="private")
        for event in (send_button.click, prompt.submit):
            event(stream_activity(send, len(chat_outputs) + 1, show_chat=True), [*chat_inputs, history],
                  [*chat_outputs, chat, activity_log, workspace_timer, chat_loading, status, stop_button, chat_task_toolbar], show_progress="hidden", concurrency_limit=4, trigger_mode="multiple", api_visibility="private").success(
                lambda: gr.File(value=None, visible=False), outputs=attachments, api_visibility="private").success(
                handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
                handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        group_outputs = [history, session_id, run_id, prompt, group_state, team_header, role_mode]
        def preview_roles(upload):
            from src.ui.role_preview import parse_preview, render_roles
            try:
                name, roles = parse_preview(upload)
                return gr.Markdown(f"✓ {escape(Path(upload).name)} · {len(roles)} roles recognized", visible=True), gr.HTML(value=render_roles(name, roles), visible=True), gr.Button(interactive=True)
            except (OSError, ValueError, TypeError) as exc:
                return gr.Markdown("Could not import roles: " + escape(str(exc)), visible=True), gr.HTML(value="", visible=False), gr.Button(interactive=False)

        def saved_roles(identity):
            from src.ui.role_preview import render_roles
            if not identity:
                return '<div class="role-empty"><div class="role-empty-icon">◉</div><strong>Your team preview appears here</strong><p>Select a saved team to review its roles before starting.</p></div>', gr.Button(interactive=False)
            saved = runs.read_run_checkpoint(identity)
            return render_roles(saved["metadata"]["scenario"], saved["metadata"]["scenario_roles"]), gr.Button(interactive=True)

        role_upload.change(preview_roles, role_upload, [role_notice, import_preview, import_role_button], api_visibility="private")
        import_role_button.click(handle_errors(import_group), role_upload,
                           [*group_outputs, teams, recent, delete_button, role_panel],
                           api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        teams.change(handle_errors(saved_roles), teams, [saved_preview, start_team], api_visibility="private")
        start_team.click(handle_errors(start_saved_group), teams, [*group_outputs, teams, recent, delete_button, role_panel],
                         api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        role_source.input(lambda source: [gr.update(visible=source == "Default roles"), gr.update(visible=source == "Saved settings"),
                                          gr.update(visible=source == "Import file"), gr.update(visible=source == "Default roles"),
                                          gr.update(visible=source == "Saved settings"), gr.update(visible=source == "Import file")],
                          role_source, [default_preview, custom_settings, import_settings, default_start, start_team, import_role_button], queue=False, api_visibility="private")
        configure_roles.click(lambda: gr.update(visible=True), outputs=role_panel, queue=False, api_visibility="private")
        for button in (close_roles, cancel_roles):
            button.click(lambda: gr.update(visible=False), outputs=role_panel, queue=False, api_visibility="private")
        demo.load(handle_errors(role_choices), outputs=teams, api_visibility="private")

        def clear_group():
            return None, gr.HTML(value='<div class="role-card"><small>CURRENT TEAM</small><strong>Default team</strong><span>4 agents · Default roles</span><div class="team-members"><div tabindex="0" class="team-member"><b>P</b><span class="team-member-name">Planner</span><span class="team-tooltip"><strong>Planner</strong><em>supervisor</em>Plans tasks, coordinates agents and manages dependencies.</span></div><div tabindex="0" class="team-member"><b>R</b><span class="team-member-name">Researcher</span><span class="team-tooltip"><strong>Researcher</strong><em>researcher</em>Investigates the task and gathers relevant evidence.</span></div><div tabindex="0" class="team-member"><b>C</b><span class="team-member-name">Coder</span><span class="team-tooltip"><strong>Coder</strong><em>coder</em>Creates and improves code and deliverables using permitted tools.</span></div><div tabindex="0" class="team-member"><b>V</b><span class="team-member-name">Verifier</span><span class="team-tooltip"><strong>Verifier</strong><em>verifier</em>Independently checks deliverables against acceptance criteria.</span></div></div></div>', visible=True), gr.Radio(value="Default roles", interactive=True), None, gr.Button(interactive=True)

        demo.load(handle_errors(recent_choices), outputs=recent, api_visibility="private")
        def remove_recent(selected):
            if not selected:
                return [gr.skip()] * (len(chat_outputs) + 1)
            if selected.startswith("team:"):
                raise ValueError("Team chats cannot be deleted from this list.")
            delete_chat(selected)
            return [], "", "", "", recent_choices(), gr.File(value=None, visible=False)

        delete_button.click(
            handle_errors(remove_recent), recent, [*chat_outputs, attachments], preprocess=False,
            js="""(selected) => {
                if (!selected) return [null];
                const label = document.querySelector("#recent-conversations input:checked")
                    ?.closest("label")?.textContent?.trim();
                if (!window.confirm(label ? "Delete chat “" + label + "”?" : "Delete the selected chat?")) return [null];
                return [selected];
            }""",
            api_visibility="private",
        ).success(handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        recent.input(handle_errors(open_recent), recent, [*group_outputs, delete_button], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
            clear_activity, outputs=activity_log, api_visibility="private")
        def new_conversation():
            return ([], "", "", "", recent_choices(), gr.update(visible=True),
                    gr.File(value=None, visible=False), *clear_group(),
                    gr.Markdown(value="", visible=False))

        new_chat.click(new_conversation,
                       outputs=[*chat_outputs, role_panel, attachments, group_state, team_header, role_mode,
                                teams, delete_button, role_notice], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
            clear_activity, outputs=activity_log, api_visibility="private")
        def start_default_roles():
            result = list(new_conversation())
            result[5] = gr.update(visible=False)
            return tuple(result)
        default_start.click(start_default_roles,
                           outputs=[*chat_outputs, role_panel, attachments, group_state, team_header, role_mode,
                                    teams, delete_button, role_notice], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        load.click(handle_errors(load_chat), session_id, [history, run_id], api_visibility="private").success(
            clear_group, outputs=[group_state, team_header, role_mode, teams, delete_button], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
            clear_activity, outputs=activity_log, api_visibility="private")
        run_id.change(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False, api_visibility="private")
        artifact.input(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False, api_visibility="private")
        workspace_timer.tick(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False,
                             show_progress="hidden", api_visibility="private")
        request_id.input(handle_errors(select_request), [run_id, request_id], request_outputs,
                         api_visibility="private")
        pending_file.input(handle_errors(select_code), [run_id, request_id, pending_file], pending_preview,
                           api_visibility="private")
        code_panel.expand(handle_errors(select_code), [run_id, request_id, pending_file], pending_preview,
                          show_progress="hidden", api_visibility="private")
        refresh_button.click(handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        resume_button.click(stream_activity(resume, len(run_outputs)), [run_id, history],
                            [*run_outputs, activity_log, workspace_timer, chat_loading], show_progress="hidden", api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        stop_button.click(handle_errors(pause_task), [run_id], [receipt], queue=False, api_visibility="private")
        for button, decision in ((approve_button, "Approve"), (reject_button, "Reject"), (save, "Answer")):
            callback = partial(decide, decision=decision)
            button.click(stream_activity(callback, len(run_outputs), decision_progress=True),
                         [run_id, request_id, response, reason, reuse_safe_tests, session_id, history],
                         [*run_outputs, activity_log, workspace_timer, chat_loading], show_progress="hidden",
                         api_visibility="private").then(
                handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        from src.ui.trace_panel import add_trace_panel
        add_trace_panel(gr, run_id)
        from src.ui.memory_panel import add_memory_panel
        add_memory_panel(gr, run_id, history, handle_errors(refresh), run_outputs)
    return demo


if __name__ == "__main__":
    import sys

    from src.ui.local_network import configure_local_proxy_bypass

    configure_local_proxy_bypass()
    import gradio as gr

    desktop = sys.argv[1:] == ["--desktop"]
    demo = build_app()
    demo.launch(
        server_name="127.0.0.1",
        share=False,
        blocked_paths=[".env", "runs"],
        prevent_thread_lock=desktop,
        css=_TASK_PANEL_CSS,
        js=_WORKSPACE_LINK_JS,
        footer_links=[],
        theme=gr.themes.Soft(
            primary_hue="indigo",
            neutral_hue="slate",
            font=["Inter", "Segoe UI", "sans-serif"],
        ),
    )
    if desktop:
        # Gradio picks the next available port when the default is occupied.
        print(f"AGENTLAB_READY {demo.local_url}", flush=True)
        demo.block_thread()
