"""File contracts for the dynamic task graph."""
from pathlib import PureWindowsPath
import re

from src.tools.files import DEFAULT_ALLOWED_EXTENSIONS, FileTools
from src.sandbox.execution_snapshot import is_test_entry
from src.orchestration.plan_validation import raise_validation_errors


ARTIFACT_SUFFIXES = DEFAULT_ALLOWED_EXTENSIONS
MAX_ARTIFACT_FILES = 64
EXECUTION_STACK_RULE = (
    "Use a Python backend unless the user explicitly requires another language. A request for a shared "
    "web app or server does not require Node.js. Use Python with SQLite for those requests when SQLite is "
    "allowed, and declare any Python web framework as a runtime dependency. Templates and standalone HTML "
    "can include inline CSS and browser JavaScript, or reference delivered static/*.css and static/*.js "
    "browser assets. Declare those referenced files alongside the app and test that they load. Do not use "
    "browser assets as server entry points or declare .json package manifests. "
    "If the user explicitly requires a separately delivered unsupported file or "
    "a different execution runtime, explain the limitation and ask which supported option they prefer."
)
_WINDOWS_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"}
_WINDOWS_RESERVED_NUMBERED = re.compile(r"(?:COM|LPT)[1-9¹²³]\Z", re.IGNORECASE)
ARTIFACT_PLANNING_RULE = (
    "Declare graph artifacts as individual .py, .md, .txt, .html or static web asset files (.css, static/*.js); "
    "directories and paths with trailing slashes (for example app/) are invalid. "
    "List files such as app.py and models.py instead of their containing folder. "
    "When HTML itself is requested, require the producer to materialize it before finishing "
    "and the final verifier to read the actual HTML. A generator alone is insufficient. "
    "Generated runtime reports, JSON, CSV, images, databases and other runtime data "
    "belong in goals and acceptance criteria as runtime requirements. Do not list them in any node's "
    "inputs or outputs. Preserve requested runtime filenames and behavior. Generate fixtures within "
    "tests or embed test data in an allowed deliverable. A generated .txt report also belongs to "
    "runtime requirements unless explicitly requested as a separately delivered file. "
    "If a report is a declared deliverable, specify how the producer will generate it with representative "
    "data before finishing. Use a temporary directory or stdout during "
    "verification. Generated web pages must work offline unless the user explicitly wants online assets. "
    "When a Coder documents or updates a README, usage guide, or implementation notes based on an upstream "
    "implementation, declare that implementation's direct dependency source .py and .html artifacts in the "
    "documentation node's inputs; test/check scripts are not implementation sources. Do not guess schema, routes, "
    "calculations, or behavior from filenames. If an output template or static asset has a matching previous/ input, "
    "declare that input on its producer node."
)


def _is_reserved_windows_name(part):
    stem = part.split(".", 1)[0].upper()
    return stem in _WINDOWS_RESERVED_NAMES or _WINDOWS_RESERVED_NUMBERED.fullmatch(stem) is not None


def artifact_paths(values):
    errors = []
    seen = set()
    for path in values:
        if (not isinstance(path, str) or not path
                or path.endswith(("/", "\\"))
                or PureWindowsPath(path).suffix.lower() not in ARTIFACT_SUFFIXES):
            errors.append(
                f"无效的子任务文件路径：{path}；必须是带支持扩展名的文件路径，不能是目录。"
            )
            continue
        parts = path.split("/")
        if PureWindowsPath(path).suffix.lower() == ".js" and "static" not in parts[:-1]:
            errors.append(f"无效的子任务文件路径：{path}；浏览器 JavaScript 资源须位于 static 目录，后端使用 Python。")
        if (not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
                    and not part.endswith(".") and not _is_reserved_windows_name(part)
                    for part in parts)
                or parts[0].lower() == "verification_tests"):
            errors.append(f"无效的子任务文件路径：{path}")
        if path.lower() in seen:
            errors.append(f"子任务文件路径重复：{path}")
        seen.add(path.lower())
    raise_validation_errors(errors)
    return tuple(values)


def _documentation_inputs(node, nodes_by_id, coder_ids):
    if (node.assigned_agent_id not in coder_ids
            or not any(PureWindowsPath(path).suffix.lower() in {".md", ".txt"} for path in node.output_files)
            or not any(term in (node.goal + " " + " ".join(node.acceptance_criteria)).lower()
                       for term in ("documentation", "document", "readme", "usage", "guide", "notes", "文档", "说明", "使用"))):
        return set()
    return {
        path for dependency_id in node.dependencies
        if nodes_by_id[dependency_id].assigned_agent_id in coder_ids
        for path in nodes_by_id[dependency_id].output_files
        if PureWindowsPath(path).suffix.lower() in {".py", ".html", ".css", ".js"}
        and not PureWindowsPath(path).name.lower().startswith(("test_", "check_"))
        and not PureWindowsPath(path).name.lower().endswith("_test.py")
    }


def complete_planned_inputs(nodes, *, coder_ids):
    """Complete files handed off by direct producers without adding dependency edges."""
    by_id = {node.id: node for node in nodes}
    for node in nodes:
        required = _documentation_inputs(node, by_id, coder_ids)
        web_consumer = any(PureWindowsPath(path).suffix.lower() in {".html", ".css", ".js"}
                           for path in node.output_files)
        test_consumer = any(is_test_entry(path) for path in node.output_files)
        if node.assigned_agent_id in coder_ids and (web_consumer or test_consumer):
            # If the frontend reads a Python entry point, include its producer's
            # companion implementation modules, but leave unrelated branches isolated.
            for dep in (by_id[identity] for identity in node.dependencies):
                if dep.assigned_agent_id not in coder_ids:
                    continue
                code = {path for path in dep.output_files
                        if PureWindowsPath(path).suffix.lower() == ".py"
                        and not PureWindowsPath(path).name.lower().startswith(("test_", "check_"))
                        and not PureWindowsPath(path).name.lower().endswith("_test.py")}
                if code.intersection(node.input_files):
                    required.update(code)
                    if test_consumer:
                        required.update(path for path in dep.output_files
                                        if PureWindowsPath(path).suffix.lower() in {".html", ".css", ".js"})
        missing = required - set(node.input_files)
        node.input_files = (*node.input_files, *sorted(missing))


def validate_contracts(task, nodes, final, *, coder_ids=("coder",)):
    errors = []
    producers = {}
    nodes_by_id = {node.id: node for node in nodes}
    original_names = {path.lower() for path in task.input_files}
    for node in nodes:
        if node.assigned_agent_id in coder_ids and not node.output_files:
            errors.append(f"Coder {node.id} 必须声明产物")
        if node.assigned_agent_id not in coder_ids and node.output_files:
            errors.append(f"只有 Coder 节点可以声明文件产物：{node.id}")
        for path in node.output_files:
            owners = producers.setdefault(path.lower(), [])
            if owners or path.lower() in original_names:
                errors.append(f"产物路径只能由一个节点拥有，且不能覆盖原始输入：{path}")
            owners.append((path, node.id))
    if final is not None:
        missing_inputs = sorted(set(task.output_files) - set(final.input_files))
        if missing_inputs:
            errors.append("最终 Verifier 必须声明所有总任务交付物为输入：" + ", ".join(missing_inputs))
    missing_outputs = sorted(set(task.output_files) - {path for owners in producers.values() for path, _ in owners})
    if missing_outputs:
        errors.append("总任务交付物缺少生产节点：" + ", ".join(missing_outputs))
    paths = sorted(original_names | producers.keys())
    if any(path.startswith(other + "/") for path in paths for other in paths):
        errors.append("文件路径与目录路径冲突")
    for node in nodes:
        missing_web_inputs = sorted(
            "previous/" + path for path in node.output_files
            if ((path.lower().endswith(".html") and "templates" in path.split("/")[:-1])
                or path.lower().endswith((".css", ".js")))
            and "previous/" + path in task.input_files and "previous/" + path not in node.input_files
        )
        if missing_web_inputs:
            errors.append(f"节点 {node.id} 必须声明继承的模板或静态资源输入："
                             + ", ".join(missing_web_inputs))
        for path in node.input_files:
            if path not in task.input_files:
                if not any(produced == path and owner in node.dependencies
                           for produced, owner in producers.get(path.lower(), ())):
                    errors.append(f"节点 {node.id} 的输入没有声明直接生产依赖：{path}")
        missing_inputs = sorted(_documentation_inputs(node, nodes_by_id, coder_ids) - set(node.input_files))
        if missing_inputs:
            errors.append(
                f"文档节点 {node.id} 必须将直接依赖的实现产物列为 inputs："
                + ", ".join(missing_inputs)
            )
    raise_validation_errors(errors)


def read_text(files, path):
    result = files.read_file(path)
    if not result.success:
        raise ValueError(f"无法读取文件 {path}：{result.error}")
    return result.output


def write_text(workspace, contents):
    files = FileTools(workspace)
    for path, content in contents.items():
        result = files.write_file(path, content)
        if not result.success:
            raise ValueError(f"无法写入文件 {path}：{result.error}")


def collect_inputs(node, original, dependencies, original_paths):
    available = {}
    for dep in node.dependencies:
        available.update(dependencies[dep].get("artifacts", {}))
    contents = {}
    for path in node.input_files:
        if path in original_paths:
            contents[path] = read_text(original, path)
        elif path in available:
            contents[path] = available[path]
        else:
            raise ValueError(f"依赖结果缺少声明的产物：{path}")
    return contents
