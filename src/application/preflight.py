"""Offline first-run checks. Only explicit, local actions can install images."""
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version

from src.application import runs
from src.application.local_files import _local_client
from src.config import load_settings
from src.evaluation.browser_acceptance import IMAGE

PYTHON_IMAGE = "python:3.13-slim"


def _docker(*args, timeout=5):
    try:
        return subprocess.run(["docker", *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=timeout, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def check():
    try:
        settings = load_settings(runs.PROJECT_ROOT)
        provider = {"deepseek": "DeepSeek", "hkgai": "HKGAI"}.get(settings.provider, "Demo")
        configured = provider != "Demo" and bool(settings.api_key.strip())
    except (ValueError, OSError):
        provider, configured = "Invalid configuration", False
    cli = bool(shutil.which("docker"))
    engine = cli and _docker("info", "--format", "{{.ServerVersion}}")
    missing = []
    if engine:
        images = [PYTHON_IMAGE, IMAGE]
        with ThreadPoolExecutor(max_workers=2) as pool:
            found = pool.map(lambda image: _docker("image", "inspect", image), images)
            missing = [image for image, exists in zip(images, found) if not exists]
    return dict(python=sys.version.split()[0], gradio=version("gradio"), provider=provider,
                configured=configured, cli=cli, engine=engine, missing=missing)


def prepare(client_host, *, open_docker=False):
    if not _local_client(client_host):
        raise ValueError("Run setup from the computer hosting AgentLab.")
    state = check()
    if open_docker:
        if not state["engine"] and sys.platform == "darwin" and state["cli"]:
            subprocess.Popen(["/usr/bin/open", "-a", "Docker"])
            return "Wait for Docker Desktop to start, then check again."
        return "Check Docker Desktop status again."
    if not state["engine"]:
        return "Install or start Docker Desktop, then check again."
    for image in state["missing"]:
        if image == PYTHON_IMAGE:
            ok = _docker("pull", PYTHON_IMAGE, timeout=600)
        elif image == IMAGE:
            directory = runs.PROJECT_ROOT / "docker"
            ok = _docker("build", "-t", IMAGE, "-f", str(directory / "Dockerfile.browser-acceptance"),
                         str(directory), timeout=1200)
        else:
            raise ValueError("Unknown image.")
        if not ok:
            return f"Could not prepare {image}. Check Docker, disk space and network, then retry."
    return "Image check finished."
