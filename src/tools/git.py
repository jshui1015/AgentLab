from __future__ import annotations

import re
import subprocess
from pathlib import Path
from time import monotonic

from src.orchestration.models import ToolResult


_SAFE_GIT_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def _safe_git_value(value: str, label: str) -> str:
    if (not isinstance(value, str) or not _SAFE_GIT_TOKEN.fullmatch(value)
            or ".." in value or value.startswith("-")):
        raise ValueError(f"{label} 格式不安全")
    return value


class GitTools:
    """Explicit git operations with no shell interpolation."""

    def __init__(self, repository: Path, timeout: float = 30):
        self.repository = Path(repository).resolve()
        self.timeout = timeout

    def _run(self, arguments: list[str]) -> ToolResult:
        started = monotonic()
        try:
            result = subprocess.run(
                ["git", *arguments],
                cwd=self.repository,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout,
                check=False,
            )
            output = (result.stdout or "").strip()
            error = (result.stderr or "").strip()
            if result.returncode != 0:
                return ToolResult(
                    False,
                    output=output,
                    error=error or f"git 退出码：{result.returncode}",
                    elapsed=monotonic() - started,
                )
            return ToolResult(True, output=output, elapsed=monotonic() - started)
        except subprocess.TimeoutExpired:
            return ToolResult(
                False,
                error=f"结果不确定：git 命令超过 {self.timeout} 秒，请人工核查",
                elapsed=monotonic() - started,
            )
        except OSError as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def status(self) -> ToolResult:
        return self._run(["status", "--short", "--branch"])

    def commit(self, message: str, paths=()) -> ToolResult:
        try:
            if not isinstance(message, str) or not message.strip():
                raise ValueError("commit message 不能为空")
            clean_paths = []
            for path in paths:
                relative = _safe_git_value(str(path).replace("\\", "/"), "path")
                resolved = (self.repository / relative).resolve()
                if not resolved.is_relative_to(self.repository):
                    raise ValueError("提交路径越出仓库")
                clean_paths.append(relative)
            if clean_paths:
                added = self._run(["add", "--", *clean_paths])
                if not added.success:
                    return added
                return self._run(["commit", "-m", message.strip(), "--", *clean_paths])
            return self._run(["commit", "-m", message.strip()])
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc))

    def push(self, remote: str = "origin", branch: str | None = None) -> ToolResult:
        try:
            remote = _safe_git_value(remote, "remote")
            if branch is None:
                return self._run(["push", remote, "HEAD"])
            branch = _safe_git_value(branch, "branch")
            return self._run(["push", remote, branch])
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc))
