"""Conversation-scoped local app commands and delivery messages."""
import re
from urllib.parse import urlsplit
import json
from src.application import deployments


def intent(text):
    text = text.strip().strip(".!?。！？ ").casefold()
    if text in {"现在运行的是哪个应用", "应用状态", "网站链接", "what app is running", "which app is running", "show me the app url"}:
        return "status"
    if re.search(r"(?:对比|比较).{0,16}(?:版本|v\d)|版本对比|compare\s+(?:with\s+)?(?:the\s+)?(?:previous\s+|earlier\s+|old\s+)?(?:versions?|v\d)|diff\s+(?:the\s+)?(?:versions?|v\d)|what\s+changed\s+between\s+v\d", text):
        return "diff"
    if re.search(r"(?:切回|回滚|恢复到?).{0,12}(?:上一版|旧版|前一版|历史版本)|(?:roll\s*back|revert|switch\s+back)\s+(?:to\s+)?(?:the\s+)?(?:previous|earlier|old)\s+version", text):
        return "rollback"
    target = r"(?:the |this |my |current |previous )?(?:app|application|website|web app|site|server)"
    for action, verbs in (("restart", "restart|relaunch"), ("stop", "stop|shut down"),
                          ("start", "start|launch|run"), ("open", "open|show")):
        if re.fullmatch(r"(?:please |can you |could you )?(?:"+verbs+r") "+target+r"(?: for me| please| again)?", text):
            return action
    if re.fullmatch(r"(?:what is |what's |show |check )?(?:the |this |current )?(?:app|application|website|server)(?: status| url| link)", text):
        return "status"
    for action, verbs in (("restart", "重新启动|重启"), ("stop", "停止|关闭|停掉|关掉"),
                          ("start", "启动|运行"), ("open", "打开"), ("status", "查看|看看|检查")):
        if re.fullmatch(r"(?:请|请你|帮我|请帮我)?(?:把)?(?:这个|当前|刚才的|刚刚的)?(?:应用|网站|网页|服务)(?:给我)?(?:"+verbs+r")(?:一下|给我)?", text) or re.fullmatch(r"(?:请|请你|帮我|请帮我)?(?:"+verbs+r")(?:这个|当前|刚才的|刚刚的)?(?:应用|网站|网页|服务)(?:状态|链接)?(?:给我|一下)?",text):
            return action
    return None


def task_context(run_id, *, include_terminal=False):
    if not run_id:return None
    from src.application import runs
    try:
        state=runs.get_run_status(run_id)
    except runs.RunPreparing:return {'status':'PREPARING'}
    except (OSError,ValueError):return None
    if state.get('status') in {'RUNNING','PENDING','WAITING_APPROVAL','WAITING_HUMAN','WAITING_FOR_HUMAN','UNKNOWN'}:
        return {'status':state['status'],'run_id':run_id}
    return {'status':state.get('status'),'active':False} if include_terminal else None


def route_request(*args, **kwargs):
    # Compatibility facade; semantic policy has one shared owner.
    from src.application.conversation_service import route_request as shared_route
    return shared_route(*args, **kwargs)


def resolve_intent(text, run_id, *, history=(), active_task=None):
    if not run_id and not active_task:return intent(text)
    route=route_request(text,run_id,history=history,active_task=active_task)
    if not route or route['kind'] in {'new','continue'}:return None
    if route['kind']=='clarify':return 'clarify'
    return 'task_control' if route['target']=='task' else route['action']


def access_status(state, expected_entries=()):
    """A reachable homepage does not establish feature-level acceptance."""
    if state.get("status") != "RUNNING" or not _delivery_origin(state.get("url")):
        return None
    from src.evaluation.feature_entries import validate_feature_entries
    try:
        entries = validate_feature_entries(state.get("feature_entries") or [])
    except (TypeError, ValueError, KeyError):
        return None
    paths = [item["path"] for item in entries]
    if expected_entries and paths != [item.get("path") for item in expected_entries]:
        return None
    verification = state.get("entry_verification") or {}
    if not paths:
        return None if verification.get("success") is False else "HOME_ONLY"
    passed = [item.get("path") for item in verification.get("features") or ()
              if isinstance(item, dict) and item.get("passed") is True]
    if verification.get("success") is True and passed == paths:
        return "VERIFIED"
    return None


def delivery_text(state, chinese=False):
    status = state.get("status")
    if status == "RUNNING":
        origin=_delivery_origin(state.get('url'))
        if not origin:return ("部署地址无效，未提供功能入口。" if chinese else "Deployment URL is invalid; no feature entry was provided.")
        access = access_status(state)
        if access == "HOME_ONLY":
            return (f"[应用首页]({origin}/) · 仅此电脑可访问，未单独验收各项功能。" if chinese else
                    f"[Application home]({origin}/) · Local to this computer. Feature entries were not individually checked.")
        verification = state.get("entry_verification") or {}
        if not access:
            reason=state.get('error') or verification.get('error') or (
                "浏览器入口验收未执行" if chinese else "Feature-entry browser verification was not run")
            return (("功能入口验收未通过，未提供可验证链接：" if chinese else
                     "Feature-entry verification did not pass; no verified links are available: ")+str(reason))
        from src.evaluation.feature_entries import validate_feature_entries
        entries = validate_feature_entries(state["feature_entries"])
        lines=["**功能入口**" if chinese else "**Feature entries**"]
        if entries:
            for entry in entries:
                label=_markdown_label(entry['name'])
                purpose=_markdown_label(entry['purpose'])
                lines.append(f"- [{label}]({origin+entry['path']}) — {purpose} · "+
                             ("已验证" if chinese else "Verified"))
        if not any(e['path'] in {'/','/index.html'} for e in entries):
            lines.append(f"- [{'应用首页' if chinese else 'Application home'}]({origin}/)")
        lines.append("仅限运行 AgentLab 的这台电脑访问。可在这里要求停止或重启。" if chinese else
                     "Local to this computer. Ask here to stop or restart it.")
        return "\n\n".join((lines[0],"\n".join(lines[1:-1]),lines[-1])) if len(lines)>2 else "\n\n".join(lines)
    if status == "STARTING":
        return "正在启动应用，链接会自动显示在这里。" if chinese else "Starting your app… The link will appear here automatically."
    if status in {"FAILED", "UNAVAILABLE"} and (state.get('upgrade') or {}).get('status')=='ROLLED_BACK':
        previous=state['upgrade'].get('previous_url')
        return (("升级未通过，已恢复旧版本：" if chinese else "Upgrade failed; the previous version was restored: ") + ("[Open previous app]("+previous+")" if previous else state['upgrade']['previous_run_id']))
    if status in {"FAILED", "UNAVAILABLE"}:
        return ("应用启动失败：" if chinese else "App startup failed: ") + str(state.get('error','Unknown error'))
    if status == "STOPPED":
        return "应用已停止。可在这里要求重新启动。" if chinese else "Application stopped. Ask here to start it again."
    return ""


def _delivery_origin(value):
    try:
        parsed=urlsplit(value)
        if (parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or parsed.username or parsed.password
                or not parsed.port or parsed.query or parsed.fragment or parsed.path not in {'','/'}):
            return None
        return f"http://127.0.0.1:{parsed.port}"
    except (TypeError,ValueError):
        return None


def _markdown_label(value):
    return re.sub(r"([\\`*_{}\[\]()#+.!|>])",r"\\\1",value)


def append_delivery(message, run_id, state=None):
    message = re.sub(r"\n\n<!-- app-delivery -->[\s\S]*?<!-- /app-delivery -->", "", message)
    try:
        state = deployments.status(run_id, inspect_container=False) if state is None else state
    except (OSError, ValueError):
        return message
    note = delivery_text(state, bool(re.search(r"[\u3400-\u9fff]",message)))
    return message + ("\n\n<!-- app-delivery -->\n\n"+note+"\n\n<!-- /app-delivery -->" if note else "")


def respond(text, run_id, action=None, *, history=(), active_task=None):
    chinese = bool(re.search(r"[\u3400-\u9fff]",text))
    try:action = action or resolve_intent(text, run_id,history=history,active_task=active_task)
    except (OSError,ValueError):
        return "暂时无法判断应用控制意图，请重试。" if chinese else "I could not determine the app operation. Please retry."
    if action is None:
        return None
    chinese = bool(re.search(r"[\u3400-\u9fff]",text))
    if action == 'unavailable':
        return "暂时无法判断应用控制意图，请重试。" if chinese else "I could not determine the app operation. Please retry."
    if action == 'task_control':
        return "当前尚不支持通过对话取消运行中的任务。请勿将它与停止已部署的应用混淆。" if chinese else "Cancelling a running task through chat is not supported yet. The application has not been stopped."
    if action == "clarify":
        return "你指的是当前应用、正在执行的任务，还是其他应用？" if chinese else "Do you mean the current app, the running task, or another application?"
    if not run_id:
        return "当前对话还没有关联的应用。" if chinese else "There is no application associated with this conversation yet."
    if action == "diff":
        from src.application.delivery_view import diff_versions
        return diff_versions(run_id, chinese=chinese)
    if action == "rollback":
        from src.application.delivery_view import rollback_version
        return rollback_version(run_id, chinese=chinese)
    if action in {'stop','open','status','restart'}:
        try:
            from src.application.delivery_view import context
            resolved=context(run_id)
            if resolved and resolved.get('available'):
                run_id=resolved['available_run_id']
        except (OSError,ValueError,KeyError):pass
    try:
        state = getattr(deployments, action)(run_id) if action in {'start','stop','restart'} else deployments.status(run_id, force=True)
        return delivery_text(state,chinese) or ("该任务没有已部署的应用。" if chinese else "This task has no deployed application.")
    except (OSError,ValueError) as exc:
        return ("无法完成应用操作：" if chinese else "Could not control the app: ") + str(exc)


def refresh_delivery(message, run_id):
    """Only replace our own app block. No Docker inspections or model calls."""
    from src.application import runs
    from src.evaluation.validation_summary import deployable
    zh = "<summary>执行详情</summary>" in message
    note = "当前没有可用入口。" if zh else "No active application link."
    try:
        state = deployments.status(run_id, inspect_container=False)
        task = runs.read_run_checkpoint(run_id)["metadata"]["task"]
        if deployable(runs.get_run_status(run_id)) and (
                state.get("status") != "RUNNING" or access_status(state, task.get("feature_entries"))):
            note = delivery_text(state, zh) or note
    except (OSError, ValueError, KeyError):
        pass
    return re.sub(r"<!-- live-deployment -->.*?<!-- /live-deployment -->",
                  lambda _: "<!-- live-deployment -->\n\n" + note + "\n\n<!-- /live-deployment -->",
                  message, flags=re.S)
