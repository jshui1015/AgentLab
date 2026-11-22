"""Bounded telemetry with metadata-only content by default."""
from contextvars import ContextVar
_secrets = ContextVar('telemetry_secrets', default=())
_mode = ContextVar('telemetry_content_mode', default=None)
import hashlib
import json
import os
import re

SECRET_KEYS = ("key", "token", "secret", "password", "authorization", "cookie", "credential")
def redact(value):
    text = str(value)
    for secret in _secrets.get():
        if secret and len(secret) >= 6:
            text = text.replace(secret, '[REDACTED]')
    for name, secret in os.environ.items():
        if any(k in name.lower() for k in SECRET_KEYS) and len(secret) >= 6:
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [REDACTED]", text)
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{6,}", "[REDACTED]", text)
    text = re.sub(r'(?i)((?:api[_-]?key|password|secret|access_token)\s*["\']?\s*[:=]\s*["\']?)[^\s,"\'}]+',
                  r"\1[REDACTED]", text)
    return text

def content(value):
    # Hash only the redacted representation, never the original secret.
    text = redact(json.dumps(value, ensure_ascii=False, default=str))
    result = {"chars": len(text), "sha256": hashlib.sha256(text.encode()).hexdigest()}
    if (_mode.get() or os.getenv("AGENTLAB_TRACE_CONTENT", "metadata")) == "redacted":
        result.update(text=text[:16384], truncated=len(text) > 16384)
    return result

def attributes(values):
    """Allowlisted callers pass small identity/numeric fields, never arbitrary bodies."""
    return {str(k): (v if isinstance(v, (bool, int, float)) or v is None
                     else redact(v)[:2000]) for k, v in values.items()}
