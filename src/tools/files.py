from __future__ import annotations

import os
import tempfile
from pathlib import Path
from time import monotonic

from src.orchestration.models import ToolResult


DEFAULT_ALLOWED_EXTENSIONS = frozenset({".md", ".txt", ".py", ".html", ".css", ".js"})
FILE_NOT_FOUND_PREFIX = "File is not available in this workspace: "


class FileTools:
    """Workspace-scoped file access with path and write-boundary checks."""

    def __init__(
        self,
        workspace: Path,
        allowed_extensions: set[str] | frozenset[str] | None = None,
        read_only_paths: tuple[Path, ...] = (),
    ):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.allowed_extensions = frozenset(
            item.lower() if item.startswith(".") else f".{item.lower()}"
            for item in (allowed_extensions or DEFAULT_ALLOWED_EXTENSIONS)
        )
        self.read_only_paths = tuple(Path(path).resolve() for path in read_only_paths)

    def resolve_path(self, relative_path: str) -> Path:
        if not isinstance(relative_path, str) or not relative_path.strip():
            raise ValueError("文件路径必须是非空字符串")
        path = Path(relative_path)
        if path.is_absolute() or path.drive:
            raise ValueError("文件路径必须是工作目录内的相对路径")
        resolved = (self.workspace / path).resolve()
        if not resolved.is_relative_to(self.workspace) or resolved == self.workspace:
            raise ValueError("文件路径越出工作目录")
        return resolved

    def _check_extension(self, path: Path) -> None:
        if path.suffix.lower() not in self.allowed_extensions:
            supported = "、".join(sorted(self.allowed_extensions))
            raise ValueError(f"不支持的文件类型，只允许：{supported}")

    def _ensure_writable(self, path: Path) -> None:
        resolved = path.resolve()
        for read_only in self.read_only_paths:
            if resolved == read_only or resolved.is_relative_to(read_only):
                raise ValueError("该路径是只读输入，不能修改")

    def _atomic_write(self, target: Path, content: str) -> None:
        if not isinstance(content, str):
            raise ValueError("文件内容必须是字符串")
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
                stream.write(content)
            os.replace(temporary, target)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def read_file(self, path: str) -> ToolResult:
        started = monotonic()
        try:
            target = self.resolve_path(path)
            self._check_extension(target)
            content = target.read_text(encoding="utf-8")
            return ToolResult(True, output=content, elapsed=monotonic() - started)
        except FileNotFoundError:
            return ToolResult(False, error=FILE_NOT_FOUND_PREFIX + path, elapsed=monotonic() - started)
        except (OSError, UnicodeError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def write_file(self, path: str, content: str) -> ToolResult:
        started = monotonic()
        try:
            target = self.resolve_path(path)
            self._check_extension(target)
            self._ensure_writable(target)
            self._atomic_write(target, content)
            return ToolResult(True, output=str(target), elapsed=monotonic() - started)
        except (OSError, UnicodeError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def update_file(self, path: str, content: str) -> ToolResult:
        """Replace an existing file's complete contents atomically."""
        started = monotonic()
        try:
            target = self.resolve_path(path)
            self._check_extension(target)
            self._ensure_writable(target)
            if not target.is_file():
                raise ValueError("只能更新工作目录内已有的文件")
            self._atomic_write(target, content)
            return ToolResult(True, output=str(target), elapsed=monotonic() - started)
        except (OSError, UnicodeError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def delete_file(self, path: str) -> ToolResult:
        started = monotonic()
        try:
            target = self.resolve_path(path)
            self._check_extension(target)
            self._ensure_writable(target)
            if not target.is_file():
                raise ValueError("只能删除工作目录内已有的文件")
            target.unlink()
            return ToolResult(True, output=str(target), elapsed=monotonic() - started)
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)
