from pathlib import Path
from time import monotonic

from src.orchestration.models import ToolResult


class FileTools:
    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)

    def resolve_path(self, relative_path: str) -> Path:
        path = Path(relative_path)
        if not relative_path or path.is_absolute() or path.drive:
            raise ValueError("文件路径必须是工作目录内的相对路径")
        resolved = (self.workspace / path).resolve()
        if not resolved.is_relative_to(self.workspace) or resolved == self.workspace:
            raise ValueError("文件路径越出工作目录")
        return resolved

    def write_file(self, path: str, content: str) -> ToolResult:
        started = monotonic()
        try:
            target = self.resolve_path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return ToolResult(True, output=str(target), elapsed=monotonic() - started)
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def read_file(self, path: str) -> ToolResult:
        started = monotonic()
        try:
            content = self.resolve_path(path).read_text(encoding="utf-8")
            return ToolResult(True, output=content, elapsed=monotonic() - started)
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)
