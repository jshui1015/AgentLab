"""Shared task-entry boundary for chat and group task extraction.

Normalize representation only. Invalid file ownership must be repaired by the
planner rather than silently dropping the user's acceptance contract.
"""
from copy import deepcopy
from pathlib import Path
import re
from src.orchestration.artifacts import MAX_ARTIFACT_FILES, artifact_paths
from src.evaluation.feature_entries import requires_feature_entries, validate_feature_entries


def normalize_task_entries(task, audit=None):
    before = deepcopy(task.get("feature_entries"))
    entries = validate_feature_entries(before, task["outputs"])
    if requires_feature_entries(task["goal"], task["outputs"]) and not entries:
        raise ValueError("Web application tasks must declare feature_entries")
    task["feature_entries"] = entries
    if audit is not None and before != entries:
        audit.append({"field": "feature_entries", "before": before, "after": deepcopy(entries),
                      "reason": "representation normalization"})
    if before != entries:
        from src.application import runs
        from src.llm.protocol_evidence import save
        import json
        save(runs.PROJECT_ROOT / "runs" / "protocol_normalizations", task["name"],
             json.dumps({"field": "feature_entries", "before": before, "after": entries}, ensure_ascii=False),
             "representation normalization; requirements preserved", 0)
    return task


def validate_task(task, input_names=()):
    optional = {"planning", "python_dependencies", "original_user_request",
                "clarifications", "requirement_tracking", "feature_entries"}
    if not isinstance(task, dict) or set(task) - optional != {"name", "goal", "inputs", "outputs", "validator"}:
        raise ValueError("任务配置字段不正确")
    from src.orchestration.planning import validate_planning
    task["planning"] = validate_planning(task.get("planning", {}))
    if not isinstance(task["name"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", task["name"]):
        raise ValueError("任务名必须是安全的ASCII标识")
    if not isinstance(task["goal"], str) or not task["goal"].strip() or len(task["goal"]) > 16000:
        raise ValueError("任务目标必须为非空文本且不超过16000字符")
    if task["inputs"] != {} or not isinstance(task["inputs"], dict):
        raise ValueError("模型必须保留inputs为空，由程序注入已授权文件，不能自行指定输入")
    if task["validator"] != "agent":
        raise ValueError("自然语言任务必须使用独立Agent验收")
    if "python_dependencies" in task:
        from src.sandbox.dependencies import validate_dependencies
        task["python_dependencies"] = validate_dependencies(task["python_dependencies"])
    if "original_user_request" in task and (
            not isinstance(task["original_user_request"], str)
            or not task["original_user_request"].strip()):
        raise ValueError("original_user_request 必须为非空字符串")
    if "clarifications" in task and (
            not isinstance(task["clarifications"], list) or any(
                not isinstance(item, dict) or set(item) != {"question", "answer"}
                or any(not isinstance(item[key], str) or not item[key].strip()
                       for key in ("question", "answer"))
                for item in task["clarifications"])):
        raise ValueError("clarifications 必须为 question/answer 字符串对象数组")
    if "requirement_tracking" in task and type(task["requirement_tracking"]) is not bool:
        raise ValueError("requirement_tracking 必须为布尔值")
    outputs = task["outputs"]
    if isinstance(outputs, list) and all(isinstance(p, str) and p for p in outputs):
        explicit_html = re.search(
            r"\b(?:deliver|submit|provide|save|export)\b[^.!?\n]{0,45}\b(?:as HTML\b|\S+\.html\b)"
            r"|(?:交付|输出|导出|保存为)[^。！？\n]{0,16}(?:HTML|\.html)",
            task["goal"], re.IGNORECASE,
        )
        if explicit_html and not any(Path(path).suffix.lower() == ".html" for path in outputs):
            name = re.search(r"\b[A-Za-z0-9_][A-Za-z0-9_.-]*\.html\b", explicit_html.group(), re.I)
            outputs.append(name.group() if name else "presentation.html")
    if (not isinstance(outputs, list) or not 1 <= len(outputs) <= MAX_ARTIFACT_FILES
            or not all(isinstance(p, str) and p for p in outputs)):
        raise ValueError(f"任务必须声明1至{MAX_ARTIFACT_FILES}个交付物")
    artifact_paths([*input_names, *outputs])
    paths = [p.lower() for p in (*input_names, *outputs)]
    if any(path.startswith(other + "/") for path in paths for other in paths):
        raise ValueError("交付物文件与目录路径冲突")
    normalize_task_entries(task)

