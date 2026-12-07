import json

from src.orchestration.models import Action


ACTION_ARGUMENTS = {
    "read_file": {"path"},
    "read_files": {"paths"},
    "write_file": {"path", "content"},
    "run_python": {"path"},
    "finish": set(),
    "report_defect": {"path", "command", "expected", "actual"},
    "request_clarification": {"question"},
    "update_file": {"path", "content"},
    "delete_file": {"path"},
    "web_search": {"query"},
    "fetch_url": {"url"},
    "git_commit": {"message"},
    "git_push": set(),
}

OPTIONAL_ARGUMENTS = {"web_search": {"limit"}, "fetch_url": {"max_chars"},
                      "git_commit": {"paths"}, "git_push": {"remote", "branch"}}


class ActionParseError(ValueError):
    pass


def validate_action(action: Action) -> Action:
    if not isinstance(action, Action):
        raise ActionParseError("必须返回 Action")
    if not isinstance(action.name, str) or action.name not in ACTION_ARGUMENTS:
        name = ascii(action.name[:80]) if isinstance(action.name, str) else "<invalid name>"
        raise ActionParseError(f"未知或未启用的动作：{name}")
    if not isinstance(action.arguments, dict):
        raise ActionParseError("arguments 必须是对象")
    keys = set(action.arguments)
    if not ACTION_ARGUMENTS[action.name] <= keys or keys - ACTION_ARGUMENTS[action.name] - OPTIONAL_ARGUMENTS.get(action.name, set()):
        raise ActionParseError(f"{action.name} 的参数缺失或包含额外字段")
    if action.name == "read_files":
        paths = action.arguments.get("paths")
        if isinstance(paths, list):
            if not 1 <= len(paths) <= 8 or any(not isinstance(p, str) or not p.strip() for p in paths):
                raise ActionParseError("read_files.paths must contain 1..8 nonempty relative path strings")
            # Canonicalize this explicitly typed argument only; never coerce other tool arguments.
            action = Action(action.name, {"paths": json.dumps(paths, ensure_ascii=False)})
    if not all(isinstance(value, str) for value in action.arguments.values()):
        raise ActionParseError("所有动作参数必须是字符串：" + ", ".join("arguments."+str(k)+" ("+type(v).__name__+")" for k,v in action.arguments.items() if not isinstance(v,str)))
    if "path" in action.arguments and not action.arguments["path"].strip():
        raise ActionParseError("path 不能为空")
    if action.name == "request_clarification" and not action.arguments["question"].strip():
        raise ActionParseError("question 不能为空")
    if action.name == "report_defect" and any(not v.strip() for v in action.arguments.values()):
        raise ActionParseError("Defect reports require a file, reproduction, expected and actual result")
    return action


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ActionParseError(f"JSON 包含重复字段：{key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ActionParseError(f"不允许 JSON 常量：{value}")


def parse_action(response: str) -> Action:
    if not isinstance(response, str):
        raise ActionParseError("模型响应必须是 JSON 文本")
    try:
        value = json.loads(response, object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ActionParseError("响应必须是单个 JSON 对象，不能带 Markdown 或解释文字") from exc
    if not isinstance(value, dict) or set(value) != {"name", "arguments"}:
        raise ActionParseError("响应必须且只能包含 name 和 arguments")
    return validate_action(Action(value["name"], value["arguments"]))
