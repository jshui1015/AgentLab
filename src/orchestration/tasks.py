from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from src.orchestration.artifacts import ARTIFACT_SUFFIXES, artifact_paths
from src.tools.files import FileTools


ALLOWED_VALIDATORS = {"word_count", "line_count", "normalize_spaces", "beijing_time", "agent"}


@dataclass(frozen=True)
class TaskDefinition:
    name: str
    goal: str
    inputs: dict[str, Path]
    outputs: tuple[str, ...]
    validator: str
    permission_policy: dict = field(default_factory=dict)
    memory_mode: str = "off"
    planning: dict | None = None
    behavior_check: str | None = None
    python_dependencies: dict | None = None
    original_user_request: str = ""
    clarifications: tuple[dict, ...] = ()
    requirement_tracking: bool = False
    browser_checks: dict | None = None
    feature_entries: tuple[dict, ...] | None = None


def _safe_relative_path(value: object, field_name: str, code=False) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} 必须是非空字符串")
    path = Path(value)
    if path.is_absolute() or path.drive or ".." in path.parts:
        raise ValueError(f"{field_name} 必须是安全的相对路径")
    if path.suffix.lower() not in (ARTIFACT_SUFFIXES if code else {".txt", ".md"}):
        raise ValueError(f"{field_name} 文件类型不受支持")
    return path.as_posix()


def load_task_definition(path: Path, project_root: Path) -> TaskDefinition:
    path = path.resolve()
    project_root = project_root.resolve()
    if not path.is_relative_to(project_root) or path.suffix.lower() != ".json":
        raise ValueError("任务配置必须是项目目录内的 JSON 文件")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取任务配置：{exc}") from exc
    if not isinstance(raw, dict) or set(raw) - {
            "name", "goal", "inputs", "outputs", "validator", "permission_policy",
            "memory_mode", "planning", "behavior_check", "python_dependencies",
            "original_user_request", "clarifications", "requirement_tracking", "browser_checks",
            "feature_entries"
    } or not {"name", "goal", "inputs", "outputs", "validator"} <= set(raw):
        raise ValueError("任务配置必须包含 name、goal、inputs、outputs、validator，可选 permission_policy、memory_mode")
    if not isinstance(raw["name"], str) or not raw["name"].strip():
        raise ValueError("任务 name 必须是非空字符串")
    if not isinstance(raw["goal"], str) or not raw["goal"].strip():
        raise ValueError("任务 goal 必须是非空字符串")
    if not isinstance(raw["inputs"], dict):
        raise ValueError("任务 inputs 必须是对象")
    inputs = {}
    for destination, source in raw["inputs"].items():
        destination = _safe_relative_path(destination, "输入目标路径", code=True)
        if not isinstance(source, str) or not source.strip():
            raise ValueError("输入源路径必须是非空字符串")
        source_relative = Path(source)
        if source_relative.is_absolute() or source_relative.drive or ".." in source_relative.parts:
            raise ValueError("输入源路径必须相对任务配置目录且不能包含 ..")
        source_path = (path.parent / source_relative).resolve()
        if not source_path.is_relative_to(project_root) or not source_path.is_file():
            raise ValueError(f"输入源文件不存在或越出项目目录：{source}")
        if source_path.suffix.lower() not in ARTIFACT_SUFFIXES:
            raise ValueError("输入源文件文件类型不受支持")
        inputs[destination] = source_path
    if not isinstance(raw["outputs"], list) or not raw["outputs"]:
        raise ValueError("任务 outputs 必须是非空数组")
    outputs = tuple(_safe_relative_path(value, "输出路径", code=True) for value in raw["outputs"])
    for name in (*inputs, *outputs):
        if Path(name).suffix.lower() == ".js":
            artifact_paths([name])
    if len(outputs) != len(set(outputs)):
        raise ValueError("任务 outputs 不能重复")
    if set(inputs).intersection(outputs):
        raise ValueError("输入文件与输出文件不能使用相同路径")
    behavior = raw.get("behavior_check")
    if behavior is not None and (behavior not in {"booking_dashboard", "workshop_standard_http", "text_cleanup_cli", "csv_totals_cli", "stats_json_cli"} or ("dashboard.py" if behavior == "booking_dashboard" else "app.py") not in outputs
                                 or raw["validator"] != "agent"):
        raise ValueError("External behavior check requires its declared entry and the agent validator")
    if raw["validator"] not in ALLOWED_VALIDATORS:
        raise ValueError("未知 validator")
    from src.tools.permission_policy import validate_permission_policy
    policy = validate_permission_policy(raw.get("permission_policy", {}))
    mode = raw.get("memory_mode", "off")
    if mode not in ("on", "off"):
        raise ValueError("memory_mode 必须为 on 或 off")
    from src.orchestration.planning import validate_planning
    planning = validate_planning(raw["planning"]) if "planning" in raw else None
    from src.sandbox.dependencies import validate_dependencies
    dependencies = validate_dependencies(raw["python_dependencies"]) if "python_dependencies" in raw else None
    original_user_request = raw.get("original_user_request")
    if original_user_request is None:
        from src.orchestration.source_policy import original_request
        original_user_request = original_request(raw["goal"])
    if not isinstance(original_user_request, str) or not original_user_request.strip():
        raise ValueError("original_user_request 必须为非空字符串")
    clarifications = raw.get("clarifications", [])
    if (not isinstance(clarifications, list) or any(
            not isinstance(item, dict) or set(item) != {"question", "answer"}
            or any(not isinstance(item[key], str) or not item[key].strip()
                   for key in ("question", "answer"))
            for item in clarifications)):
        raise ValueError("clarifications 必须为 question/answer 字符串对象数组")
    browser_checks=raw.get('browser_checks')
    if browser_checks is not None:
        from src.evaluation.browser_acceptance import validate_plan
        if not isinstance(browser_checks,dict) or set(browser_checks)-{'entry','framework','path','steps'}:
            raise ValueError('Invalid browser_checks configuration')
        if browser_checks.get('entry') not in outputs or browser_checks.get('framework') not in {'static','flask','python_http'}:
            raise ValueError('Browser entry must be a declared output with a supported framework')
        validate_plan({key:value for key,value in browser_checks.items() if key in {'path','steps'}})
    from src.evaluation.feature_entries import requires_feature_entries, validate_feature_entries
    feature_entries = validate_feature_entries(raw.get('feature_entries'), outputs)
    if ('feature_entries' in raw and requires_feature_entries(raw['goal'], outputs)
            and not feature_entries):
        raise ValueError("Web application tasks must declare feature_entries")
    requirement_tracking = raw.get("requirement_tracking", False)
    if type(requirement_tracking) is not bool:
        raise ValueError("requirement_tracking 必须为布尔值")
    return TaskDefinition(raw["name"].strip(), raw["goal"].strip(), inputs,
                          outputs, raw["validator"], policy, mode, planning, behavior, dependencies,
                          original_user_request, tuple(clarifications), requirement_tracking, browser_checks,
                          tuple(feature_entries) if 'feature_entries' in raw else None)


def prepare_workspace(definition: TaskDefinition, workspace: Path) -> None:
    files = FileTools(workspace)
    for destination, source in definition.inputs.items():
        target = files.resolve_path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
