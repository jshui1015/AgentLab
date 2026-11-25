"""Build reusable Python environments from validated package declarations."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Lock

from src.sandbox.runner import BASE_IMAGE, DockerRunner
from src.sandbox.docker_errors import DockerEnvironmentError
from src.orchestration.plan_validation import raise_validation_errors


def validate_dependencies(value):
    if not isinstance(value, dict) or set(value) != {"runtime", "test"}:
        raise ValueError("python_dependencies must contain runtime and test arrays")
    normalized = {}
    errors = []
    for scope in ("runtime", "test"):
        specs = value[scope]
        if not isinstance(specs, list) or len(specs) > 8:
            errors.append(f"python_dependencies.{scope} must contain at most eight packages")
            continue
        packages = set()
        for index, spec in enumerate(specs, 1):
            match = re.fullmatch(r"([a-zA-Z0-9][a-zA-Z0-9._-]{0,63})(==[0-9][a-zA-Z0-9.]{0,31})?", spec) if isinstance(spec, str) else None
            if not match:
                errors.append(f"python_dependencies.{scope}[{index}]: Use package names or exact versions "
                              "from the package index. URLs and install options are unsupported.")
                continue
            packages.add(re.sub(r"[-_.]+", "-", match[1]).lower() + (match[2] or ""))
        normalized[scope] = sorted(packages)
    raise_validation_errors(errors)
    return normalized


def prepare_image(base, dependencies):
    dependencies = validate_dependencies(dependencies)
    specs = sorted(set(dependencies["runtime"] + dependencies["test"]))
    if not specs:
        return base
    base_id = DockerRunner(base).execution_config()["image"]
    policy = "wheels-v4"
    digest = hashlib.sha256(json.dumps([base_id, policy, specs]).encode()).hexdigest()
    tag = "agentlab-python-deps:" + digest[:32]
    runner = DockerRunner(tag)
    try:
        return runner.execution_config()["image"]
    except DockerEnvironmentError as exc:
        if exc.code != "docker_image_missing":
            raise
    pip = ["python", "-m", "pip", "--isolated"]
    download = [*pip, "download", "--only-binary=:all:", "--dest", "/wheels",
                "--constraint", "/agentlab-base-lock.txt", *specs]
    install = [*pip, "install", "--no-index", "--only-binary=:all:", "--constraint", "/agentlab-base-lock.txt",
               "--find-links", "/wheels", "--no-cache-dir", *specs]
    base_tag = "agentlab-python-base:" + base_id.removeprefix("sha256:")
    freeze = ["python", "-c", "import pathlib, subprocess, sys; pathlib.Path('/agentlab-base-lock.txt').write_bytes(subprocess.check_output([sys.executable, '-m', 'pip', 'freeze', '--all']))"]
    dockerfile = (
        "# syntax=docker/dockerfile:1\n"
        f"FROM {base_tag} AS previous\n"
        f"RUN --network=none {json.dumps(freeze)}\n"
        f"FROM {BASE_IMAGE} AS wheels\n"
        "COPY --from=previous /agentlab-base-lock.txt /agentlab-base-lock.txt\n"
        f"RUN {json.dumps(download)}\n"
        "FROM previous\n"
        f"RUN --network=none --mount=type=bind,from=wheels,source=/wheels,target=/wheels {json.dumps(install)}\n"
        "RUN --network=none [\"python\", \"-m\", \"pip\", \"check\"]\n"
        "RUN --network=none [\"python\", \"-c\", \"import pathlib, subprocess, sys; pathlib.Path('/agentlab-python-lock.txt').write_bytes(subprocess.check_output([sys.executable, '-m', 'pip', 'freeze', '--all']))\"]\n"
    )
    try:
        tagged = subprocess.run(["docker", "tag", base_id, base_tag],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        if tagged.returncode:
            raise ValueError(f"Could not pin base image {base_id}: {tagged.stderr.strip()}")
        build = subprocess.run(["docker", "build", "--tag", tag, "-"], input=dockerfile,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Python environment blocked for {', '.join(specs)}: {exc}") from exc
    if build.returncode:
        lines = (build.stderr or build.stdout).strip().splitlines()
        errors = [line.strip() for line in lines if "ERROR" in line or "No matching distribution" in line]
        detail = "\n".join((errors or lines)[-6:])
        raise ValueError(f"Python environment blocked for {', '.join(specs)}: {detail}")
    return runner.execution_config()["image"]


class DependencyRecovery:
    """One task-wide environment upgrade, serialized with Python execution."""

    def __init__(self, state):
        self.state = state
        self.lock = Lock()

    def supplement(self, failure, workspace):
        module = failure["module"]
        # A dotted import failure usually means an incompatible version or a
        # missing application submodule, rather than a missing distribution.
        if (self.state.get("supplement") or "." in module or module in sys.stdlib_module_names
                or (workspace / (module + ".py")).exists() or (workspace / module).exists()):
            return False
        spec = self.state["import_map"].get(module)
        if not spec:
            return False
        dependencies = self.state["dependencies"]
        name = spec.split("==")[0]
        if any(item.split("==")[0] == name for group in dependencies.values() for item in group):
            return False
        updated = {"runtime": sorted([*dependencies["runtime"], spec]), "test": dependencies["test"]}
        record = {**failure, "package": spec, "status": "FAILED"}
        self.state["supplement"] = record
        try:
            image = prepare_image(self.state["image"], {"runtime": [spec], "test": []})
            with tempfile.TemporaryDirectory(prefix="agentlab-import-") as folder:
                workspace = Path(folder)
                (workspace / "check_import.py").write_text(
                    f"from importlib.util import find_spec\nassert find_spec({module!r}) is not None\n",
                    encoding="utf8",
                )
                check = DockerRunner(image).run_python(workspace, "check_import.py")
            if not check.success:
                raise ValueError(f"{spec} did not provide import {module!r}: {check.error.strip()}")
        except (ValueError, OSError) as exc:
            record["error"] = str(exc)
            raise ValueError(f"Could not supplement {module!r} with {spec}: {exc}") from exc
        self.state.update(image=image, dependencies=updated)
        record.update(status="SUCCEEDED", new_image=image)
        return True


def recovery_import_map(config):
    # Operator mappings identify the intended distribution independently of
    # untrusted script stderr. Never install a guessed package name.
    mapping = {"flask": "flask", "PIL": "pillow", "yaml": "pyyaml",
               "streamlit": "streamlit==1.50.0", "pandas": "pandas"}
    extra = json.loads(config or "{}")
    if not isinstance(extra, dict) or any(
        not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key) for key in extra
    ):
        raise ValueError("AGENTLAB_PYTHON_IMPORT_MAP must map top-level imports to package names")
    for key, spec in extra.items():
        mapping[key] = validate_dependencies({"runtime": [spec], "test": []})["runtime"][0]
    return mapping
