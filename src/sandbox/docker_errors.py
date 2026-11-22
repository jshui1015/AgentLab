"""Actionable failures from Docker environment inspection."""
import re

class DockerEnvironmentError(ValueError):
    def __init__(self, code, summary, advice, detail=""):
        self.code = code
        self.advice = advice
        # Docker may include a credential-bearing endpoint in a transport error.
        detail = re.sub(r"([a-zA-Z][\w+.-]*://)[^/\s@]+@",r"\1[REDACTED]@",str(detail))
        detail = re.sub(r"(?i)\bBearer\s+\S+","Bearer [REDACTED]",detail)
        self.detail = detail.strip()[:1200]
        super().__init__(summary + " " + advice + (f" Details: {self.detail}" if self.detail else ""))

def inspect_error(image, detail):
    lower = detail.lower()
    if any(word in lower for word in ("permission denied","access is denied","access denied")):
        return DockerEnvironmentError("docker_access_denied","Docker access was denied.",
            "Check Docker context and local Docker access permissions; do not disable sandbox protections.",detail)
    if any(word in lower for word in ("failed to connect","cannot connect","is the docker daemon running",
            "error during connect","dockerdesktoplinuxengine","connection refused","daemon is not running")):
        return DockerEnvironmentError("docker_engine_unavailable","Docker engine is unavailable.",
            "Start Docker Desktop and wait for the Linux engine to be running, then check docker info before retrying the task.",detail)
    if "no such image" in lower or "no such object" in lower:
        return DockerEnvironmentError("docker_image_missing",f"Required Docker image {image!r} is not available locally.",
            "For python:3.13-slim, run docker pull python:3.13-slim. For a prepared dependency image, rebuild its trusted environment.",detail)
    return DockerEnvironmentError("docker_image_inspect_failed",f"Could not inspect Docker image {image!r}.",
        "Check docker info, docker context show and the image name before retrying.",detail)
