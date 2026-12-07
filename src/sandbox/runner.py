from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from time import monotonic
from uuid import uuid4

from src.orchestration.models import ToolResult
from src.tools.files import FileTools
from src.orchestration.activity import activity
from src.sandbox.docker_errors import DockerEnvironmentError, inspect_error


BASE_IMAGE = "python:3.13-slim"
STREAMLIT_IMAGE = "agentlab-python-streamlit:1.50.0"


def missing_dependency(result, script, runner):
    """Extract an uncaught Python import failure from the execution result."""
    if result.success:
        return None
    lines = result.error.strip().splitlines()
    match = re.fullmatch(r"ModuleNotFoundError: No module named '([\w.]+)'", lines[-1]) if lines else None
    if not match:
        return None
    module = match[1]
    image = getattr(runner, "image", BASE_IMAGE)
    return {"module": module, "image": image, "script": script}


def dependency_feedback(failure):
    module = failure["module"]
    if module.split(".")[0] in {"pytest", "_pytest"}:
        advice = "Replace pytest with standard-library unittest or assertions and rerun."
    else:
        advice = ("Check the import and workspace paths. If this is an external runtime dependency, "
                  "report it as unverified until a prepared image supplies it. "
                  "Declare the distribution in the task or configure a trusted import mapping.")
    return (f'{failure["script"]}: missing Python module {module!r} in {failure["image"]}. '
            f'The execution container is offline. {advice} Do not attempt pip install in the task.')


def unresolved_dependency(events):
    for event in reversed(events):
        if event.get("action") == "run_python":
            return event.get("missing_dependency")
    return None


class DockerRunner:
    def __init__(self, image: str = BASE_IMAGE, timeout: float = 30):
        self.image = image
        self.timeout = timeout

    def environment_contract(self):
        description = (
            f"Python 3.13, Docker image {self.image}, no network. "
            "Use unittest or assertions for tests; pytest is not provisioned. "
            "Declare application runtime dependencies separately from test tools. "
            "Do not install packages during task execution."
        )
        if self.image == STREAMLIT_IMAGE:
            return description + (
                " Streamlit 1.50.0 and its dependencies are present. "
                "Test the actual page offline with streamlit.testing.v1.AppTest: change the date inputs, "
                "rerun, and assert updated charts and summaries, including cancellations where required."
            )
        return description + " Only the Python standard library is guaranteed."

    def execution_config(self):
        try:
            inspected = subprocess.run(
                ["docker","image","inspect","--format","{{.Id}}",self.image],
                capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=10)
        except FileNotFoundError as exc:
            raise DockerEnvironmentError("docker_cli_missing","Docker CLI was not found.",
                "Install Docker Desktop or restore docker to PATH, then restart the terminal.") from exc
        except PermissionError as exc:
            raise DockerEnvironmentError("docker_access_denied","Docker CLI access was denied.",
                "Check local Docker execution permissions without disabling sandbox protections.",str(exc)) from exc
        except subprocess.TimeoutExpired as exc:
            raise DockerEnvironmentError("docker_inspect_timeout","Docker image inspection timed out.",
                "Check that Docker Desktop has finished starting and docker info responds, then retry.") from exc
        except (OSError, subprocess.SubprocessError) as exc:
            raise DockerEnvironmentError("docker_inspect_failed","Docker image inspection could not run.",
                "Check Docker Desktop, docker info and local execution permissions.",str(exc)) from exc
        if inspected.returncode:
            raise inspect_error(self.image,inspected.stderr or inspected.stdout)
        if not re.fullmatch(r"sha256:[0-9a-f]{64}",inspected.stdout.strip()):
            raise DockerEnvironmentError("docker_image_id_invalid","Docker returned an invalid immutable image ID.",
                "Check docker image inspect and the active Docker context.",
                inspected.stdout)
        return {'image':inspected.stdout.strip(),'timeout':self.timeout,'network':'none','cpus':1,
                'memory':'256m','pids':64,'cap_drop':'ALL','no_new_privileges':True,
                'root_readonly':True,'tmpfs':'/tmp:rw,nosuid,size=64m',
                'user':f'{os.getuid()}:{os.getgid()}' if os.name=='posix' else None,
                'argv':['python','-B','-X','utf8'],'pythonpath':'/workspace'}

    def run_snapshot(self, workspace, script, output_root, outputs):
        return self.run_python(workspace,script, output_root=output_root, outputs=outputs)

    def run_python(self, workspace: Path, script: str, *, output_root=None, outputs=(), cli_guard=None, test_runner=None) -> ToolResult:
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
        entry = target.relative_to(files.workspace).as_posix()
        guard_mount = []
        interpreter_args = ["python", "-B", "-X", "utf8", entry]
        if cli_guard is not None and test_runner is None:
            test_runner=Path(__file__).with_name("test_runner.py")
        if test_runner is not None:
            if output_root is None:raise ValueError('Trusted tests require an immutable execution snapshot')
            guard_mount += ["--mount", f"type=bind,source={test_runner},target=/agentlab-test-runner.py,readonly"]
            interpreter_args = ["python", "-I", "-S", "-B", "-X", "utf8", "/agentlab-test-runner.py", "test", entry]
        if cli_guard is not None:
            if output_root is None or outputs:
                raise ValueError("Scoped CLI verification requires a fully read-only snapshot")
            guard_mount += ["--mount", f"type=bind,source={cli_guard},target=/agentlab-cli-guard.py,readonly"]
            interpreter_args = ["python", "-I", "-S", "-B", "-X", "utf8", "/agentlab-cli-guard.py", "test", entry]
        command = [
            "docker", "run", "--rm", "--name", name, *user,
            "--network", "none", "--cpus", "1", "--memory", "256m",
            "--pids-limit", "64", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--read-only",
            "--tmpfs", "/tmp:rw,nosuid,size=64m",
            "--mount", f"type=bind,source={files.workspace},target=/workspace" + (",readonly" if output_root is not None else ""),
            *output_mounts, *python_path, *guard_mount,
            "--workdir", "/workspace", self.image, *interpreter_args,
        ]
        label = f"Running in Docker · {target.relative_to(files.workspace).as_posix()}"
        activity_key = ("docker", name)
        try:
            activity(label, key=activity_key, state="running", priority=40)
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=self.timeout, check=False,
            )
            activity(f"{label} · Exit code {result.returncode}", key=activity_key,
                     state="succeeded" if result.returncode == 0 else "failed", elapsed=monotonic() - started)
            return ToolResult(
                result.returncode == 0, output=result.stdout,
                error=result.stderr if result.returncode == 0 else (
                    result.stderr or f"容器退出码：{result.returncode}"
                ),
                elapsed=monotonic() - started,
            )
        except subprocess.TimeoutExpired:
            activity(f"{label} · Timed out", key=activity_key, state="failed", elapsed=monotonic() - started)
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
            activity(label, key=activity_key, state="failed", elapsed=monotonic() - started)
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)
