"""Conversation-scoped local app commands and delivery messages."""
import re
from src.application import deployments


def intent(text):
    text = text.strip().strip(".!?。！？ ").casefold()
    if text in {"现在运行的是哪个应用", "应用状态", "网站链接", "what app is running", "which app is running", "show me the app url"}:
        return "status"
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


def delivery_text(state, chinese=False):
    status = state.get("status")
    if status == "RUNNING":
        return (("**应用已启动**：[打开应用](" + state['url'] + ")\n\n仅限运行 AgentLab 的这台电脑访问。可在这里要求停止或重启。") if chinese else
                "**Application ready** · [Open app]("+state['url']+")\n\nLocal to this computer. Ask here to stop or restart it.")
    if status == "STARTING":
        return "正在启动应用，链接会自动显示在这里。" if chinese else "Starting your app… The link will appear here automatically."
    if status in {"FAILED", "UNAVAILABLE"}:
        return ("应用启动失败：" if chinese else "App startup failed: ") + str(state.get('error','Unknown error'))
    if status == "STOPPED":
        return "应用已停止。可在这里要求重新启动。" if chinese else "Application stopped. Ask here to start it again."
    return ""


def append_delivery(message, run_id, state=None):
    message = re.sub(r"\n\n<!-- app-delivery -->[\s\S]*?<!-- /app-delivery -->", "", message)
    try:
        state = deployments.status(run_id) if state is None else state
    except (OSError, ValueError):
        return message
    note = delivery_text(state, bool(re.search(r"[\u3400-\u9fff]",message)))
    return message + ("\n\n<!-- app-delivery -->\n\n"+note+"\n\n<!-- /app-delivery -->" if note else "")


def respond(text, run_id):
    action = intent(text)
    if action is None:
        return None
    chinese = bool(re.search(r"[\u3400-\u9fff]",text))
    if not run_id:
        return "当前对话还没有关联的应用。" if chinese else "There is no application associated with this conversation yet."
    try:
        state = getattr(deployments, action)(run_id) if action in {'start','stop','restart'} else deployments.status(run_id)
        return delivery_text(state,chinese) or ("该任务没有已部署的应用。" if chinese else "This task has no deployed application.")
    except (OSError,ValueError) as exc:
        return ("无法完成应用操作：" if chinese else "Could not control the app: ") + str(exc)
