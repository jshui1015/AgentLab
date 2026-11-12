from __future__ import annotations

import os
import subprocess
from pathlib import Path
from time import monotonic
from uuid import uuid4

from src.orchestration.models import ToolResult
from src.tools.files import FileTools


class DockerRunner:
    def __init__(self, image: str = "python:3.13-slim", timeout: float = 30):
        self.image = image
        self.timeout = timeout

    def run_python(self, workspace: Path, script: str) -> ToolResult:
        started = monotonic()
        try:
            files = FileTools(workspace)
            target = files.resolve_path(script)
            if target.suffix != ".py" or not target.is_file():
                raise ValueError("待执行文件必须是工作目录内已有的 .py 文件")
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

        name = "agentlab-" + uuid4().hex
        # With all capabilities dropped, container root cannot bypass a Linux
        # workspace's owner permissions. Match the caller rather than widening
        # directory permissions or restoring container capabilities.
        user = ["--user", f"{os.getuid()}:{os.getgid()}"] if os.name == "posix" else []
        command = [
            "docker", "run", "--rm", "--name", name, *user,
            "--network", "none", "--cpus", "1", "--memory", "256m",
            "--pids-limit", "64", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--read-only",
            "--tmpfs", "/tmp:rw,nosuid,size=64m",
            "--mount", f"type=bind,source={files.workspace},target=/workspace",
            "--workdir", "/workspace", self.image,
            "python", "-X", "utf8", target.relative_to(files.workspace).as_posix(),
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=self.timeout, check=False,
            )
            return ToolResult(
                result.returncode == 0, output=result.stdout,
                error=result.stderr if result.returncode == 0 else (
                    result.stderr or f"容器退出码：{result.returncode}"
                ),
                elapsed=monotonic() - started,
            )
        except subprocess.TimeoutExpired:
            # Killing the Docker client alone does not stop its container.
            error = f"执行超过 {self.timeout} 秒"
            try:
                cleanup = subprocess.run(
                    ["docker", "rm", "--force", name], capture_output=True,
                    text=True, encoding="utf-8", errors="replace",
                    timeout=10, check=False,
                )
                if cleanup.returncode and "No such container" not in cleanup.stderr:
                    error += f"；容器清理失败（{name}）：{cleanup.stderr}"
            except (OSError, subprocess.TimeoutExpired) as exc:
                error += f"；容器清理失败（{name}）：{exc}"
            return ToolResult(False, error=error, elapsed=monotonic() - started)
        except OSError as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)
