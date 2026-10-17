import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


CONFIG_KEYS = {"AGENTLAB_AGENT", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"}


@dataclass(frozen=True)
class Settings:
    agent: str = "mock"
    provider: str = "mock"
    base_url: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)


def load_settings(root: Path, environ: Mapping[str, str] | None = None) -> Settings:
    """Read simple KEY=value .env entries; process environment takes precedence.

    No variable expansion, multiline values, or inline comment syntax is supported.
    """
    values = {}
    path = root / ".env"
    if path.is_file():
        for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator:
                raise ValueError(f".env 第 {line_number} 行缺少等号")
            key, value = key.strip(), value.strip()
            if key in CONFIG_KEYS:
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values[key] = value
    environment = os.environ if environ is None else environ
    values.update({key: environment[key] for key in CONFIG_KEYS if key in environment})
    settings = Settings(
        agent=values.get("AGENTLAB_AGENT", "mock"),
        provider=values.get("LLM_PROVIDER", "mock"),
        base_url=values.get("LLM_BASE_URL", ""), model=values.get("LLM_MODEL", ""),
        api_key=values.get("LLM_API_KEY", ""),
    )
    if settings.agent not in {"mock", "json-mock", "deepseek"}:
        raise ValueError("AGENTLAB_AGENT 只允许 mock、json-mock、deepseek")
    if settings.provider not in {"mock", "deepseek", "hkgai"}:
        raise ValueError("LLM_PROVIDER 只允许 mock、deepseek、hkgai")
    return settings
