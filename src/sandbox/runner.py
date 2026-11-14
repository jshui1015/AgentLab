from __future__ import annotations

import os
import subprocess
from pathlib import Path
from time import monotonic
from uuid import uuid4

from src.orchestration.models import ToolResult
from src.tools.files import FileTools
from src.orchestration.activity import activity


class DockerRunner:
    def __init__(self, image: str = "python:3.13-slim", timeout: float = 30):
        self.image = image
        self.timeout = timeout

    def execution_config(self):
        try:
            inspected=subprocess.run(['docker','image','inspect','--format','{{.Id}}',self.image],capture_output=True,text=True,timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('无法检查受控 Docker 镜像：' + str(exc)) from exc
        if inspected.returncode or not inspected.stdout.strip().startswith('sha256:'):
            raise ValueError('无法解析受控镜像的不可变ID')
        return {'image':inspected.stdout.strip(),'timeout':self.timeout,'network':'none','cpus':1,
                'memory':'256m','pids':64,'cap_drop':'ALL','no_new_privileges':True,
                'root_readonly':True,'tmpfs':'/tmp:rw,nosuid,size=64m',
                'user':f'{os.getuid()}:{os.getgid()}' if os.name=='posix' else None,
                'argv':['python','-B','-X','utf8'],'pythonpath':'/workspace'}

    def run_snapshot(self, workspace, script, output_root, outputs):
        return self.run_python(workspace,script, output_root=output_root, outputs=outputs)

    def run_python(self, workspace: Path, script: str, *, output_root=None, outputs=()) -> ToolResult:
        started = monotonic()
        try:
            files = FileTools(workspace)
            target = files.resolve_path(script)
            if target.suffix.lower() != ".py" or not target.is_file():
                raise ValueError("待执行文件必须是工作目录内已有的 .py 文件")
        except (OSError, ValueError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

        name = "agentlab-" + uuid4().hex
        # With all capabilities dropped, container root cannot bypass a Linux
        # workspace's owner permissions. Match the caller rather than widening
        # directory permissions or restoring container capabilities.
        user = ["--user", f"{os.getuid()}:{os.getgid()}"] if os.name == "posix" else []
        output_mounts=[]
        python_path = ["--env", "PYTHONPATH=/workspace"] if output_root is not None else []
        for output in outputs:
            output_mounts += ["--mount", f"type=bind,source={Path(output_root)/output},target=/workspace/{output}"]
        command = [
            "docker", "run", "--rm", "--name", name, *user,
            "--network", "none", "--cpus", "1", "--memory", "256m",
            "--pids-limit", "64", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--read-only",
            "--tmpfs", "/tmp:rw,nosuid,size=64m",
            "--mount", f"type=bind,source={files.workspace},target=/workspace" + (",readonly" if output_root is not None else ""),
            *output_mounts, *python_path,
            "--workdir", "/workspace", self.image,
            "python", "-B", "-X", "utf8", target.relative_to(files.workspace).as_posix(),
        ]
        try:
            activity(f"Docker execution · python -B -X utf8 {target.relative_to(files.workspace).as_posix()!r}")
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=self.timeout, check=False,
            )
            activity(f"Docker finished · Exit code {result.returncode} · {monotonic() - started:.2f} s")
            return ToolResult(
                result.returncode == 0, output=result.stdout,
                error=result.stderr if result.returncode == 0 else (
                    result.stderr or f"容器退出码：{result.returncode}"
                ),
                elapsed=monotonic() - started,
            )
        except subprocess.TimeoutExpired:
            activity(f"Docker timeout · {self.timeout} s")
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
