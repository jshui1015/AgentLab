"""Telemetry-only configuration; does not mutate model/provider settings."""
import os
from pathlib import Path
KEYS = {"AGENTLAB_OBSERVABILITY_ENABLED", "AGENTLAB_TRACE_CONTENT", "AGENTLAB_TRACE_EXPORTER",
        "LANGFUSE_BASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_PROJECT_ID"}
def options(root=None):
    root = Path(root) if root else Path(__file__).resolve().parents[2]
    values = {}
    path = root / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key.strip() in KEYS:
                values[key.strip()] = value.strip().strip("\"'")
    values.update({k: os.environ[k] for k in KEYS if k in os.environ})
    return values
