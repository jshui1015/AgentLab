"""File contracts for the dynamic task graph."""
from pathlib import PureWindowsPath
import re

from src.tools.files import FileTools


ARTIFACT_SUFFIXES = frozenset({".py", ".md", ".txt"})
ARTIFACT_PLANNING_RULE = (
    "Only .py, .md and .txt may be declared as task deliverables or graph inputs/outputs. "
    "HTML, JSON, CSV, images, databases and other files created or consumed by the delivered program "
    "belong in goals and acceptance criteria as runtime requirements. Do not list them in any node's "
    "inputs or outputs. Preserve requested runtime filenames and behavior. Generate fixtures within "
    "tests or embed test data in an allowed deliverable. A generated .txt report also belongs to "
    "runtime requirements unless explicitly requested as a separately delivered file. "
    "If a report is a declared deliverable, specify how the producer will generate it with representative "
    "data before finishing. Use a temporary directory or stdout during "
    "verification. Generated web pages must work offline unless the user explicitly wants online assets."
)


def artifact_paths(values):
    for path in values:
        parts = path.split("/")
        if (not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
                    and not part.endswith(".") and not PureWindowsPath(part).is_reserved()
                    for part in parts)
                or PureWindowsPath(path).suffix.lower() not in ARTIFACT_SUFFIXES
                or parts[0].lower() == "verification_tests"):
            raise ValueError(f"无效的子任务文件路径：{path}")
    if len({path.lower() for path in values}) != len(values):
        raise ValueError("子任务文件路径重复")
    return tuple(values)


def validate_contracts(task, nodes, final, *, coder_ids=("coder",)):
    producers = {}
    for node in nodes:
        if node.assigned_agent_id in coder_ids and not node.output_files:
            raise ValueError(f"Coder {node.id} 必须声明产物")
        if node.assigned_agent_id not in coder_ids and node.output_files:
            raise ValueError("只有 Coder 节点可以声明文件产物")
        for path in node.output_files:
            if path.lower() in producers or path.lower() in {p.lower() for p in task.input_files}:
                raise ValueError(f"产物路径只能由一个节点拥有，且不能覆盖原始输入：{path}")
            producers[path.lower()] = (path, node.id)
    if not set(task.output_files) <= set(final.input_files):
        raise ValueError("最终 Verifier 必须声明所有总任务交付物为输入")
    if not set(task.output_files) <= {path for path, _ in producers.values()}:
        raise ValueError("总任务交付物缺少生产节点")
    paths = [path.lower() for path in task.input_files] + list(producers)
    if any(path.startswith(other + "/") for path in paths for other in paths):
        raise ValueError("文件路径与目录路径冲突")
    for node in nodes:
        for path in node.input_files:
            if path not in task.input_files:
                producer = producers.get(path.lower())
                if producer is None or producer[0] != path or producer[1] not in node.dependencies:
                    raise ValueError(f"节点 {node.id} 的输入没有声明直接生产依赖：{path}")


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
