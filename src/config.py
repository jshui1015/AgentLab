import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


CONFIG_KEYS = {"AGENTLAB_AGENT", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY",
               "AI_REVIEW_BASE_URL", "AI_REVIEW_MODEL", "AI_REVIEW_API_KEY", "AGENTLAB_GIT_REMOTE", "AGENTLAB_WEB_ALLOW_FAKE_IP",
               "AGENTLAB_SEARCH_PROVIDER", "AGENTLAB_SEARCH_BASE_URL", "AGENTLAB_SEARCH_API_KEY",
               "AGENTLAB_PYTHON_IMPORT_MAP"}


@dataclass(frozen=True)
class Settings:
    agent: str = "mock"
    provider: str = "mock"
    base_url: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)
    git_remote: str = ""
    web_allow_fake_ip: bool = False
    search_provider: str = "bing"
    search_base_url: str = ""
    search_api_key: str = field(default="", repr=False)
    python_import_map: str = "{}"


def web_tool_options(settings):
    return {
        "allow_fake_ip": getattr(settings, "web_allow_fake_ip", False),
        "search_provider": getattr(settings, "search_provider", "bing"),
        "search_base_url": getattr(settings, "search_base_url", ""),
        "search_api_key": getattr(settings, "search_api_key", ""),
    }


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
    # Teacher-provided aliases take precedence over legacy provider settings.
    if values.get("LLM_PROVIDER") == "hkgai" or (not values.get("LLM_PROVIDER") and any(values.get(key) for key in ("AI_REVIEW_BASE_URL", "AI_REVIEW_MODEL", "AI_REVIEW_API_KEY"))):
        values["LLM_PROVIDER"] = "hkgai"
        for target, alias in (("LLM_BASE_URL", "AI_REVIEW_BASE_URL"),
                              ("LLM_MODEL", "AI_REVIEW_MODEL"),
                              ("LLM_API_KEY", "AI_REVIEW_API_KEY")):
            values[target] = values.get(alias, "")
    settings = Settings(
        agent=values.get("AGENTLAB_AGENT", "mock"),
        provider=values.get("LLM_PROVIDER", "mock"),
        base_url=values.get("LLM_BASE_URL", ""), model=values.get("LLM_MODEL", ""),
        api_key=values.get("LLM_API_KEY", ""),
        git_remote=values.get("AGENTLAB_GIT_REMOTE", ""),
        web_allow_fake_ip=values.get("AGENTLAB_WEB_ALLOW_FAKE_IP", "0") == "1",
        search_provider=values.get("AGENTLAB_SEARCH_PROVIDER", "bing").strip().lower(),
        search_base_url=values.get("AGENTLAB_SEARCH_BASE_URL", "").strip(),
        search_api_key=values.get("AGENTLAB_SEARCH_API_KEY", ""),
        python_import_map=values.get("AGENTLAB_PYTHON_IMPORT_MAP", "{}"),
    )
    if settings.agent not in {"mock", "json-mock", "deepseek", "hkgai"}:
        raise ValueError("AGENTLAB_AGENT 只允许 mock、json-mock、deepseek、hkgai")
    if settings.provider not in {"mock", "deepseek", "hkgai"}:
        raise ValueError("LLM_PROVIDER 只允许 mock、deepseek、hkgai")
    if settings.search_provider not in {"bing", "duckduckgo", "wikipedia", "http_json"}:
        raise ValueError("AGENTLAB_SEARCH_PROVIDER must be bing, duckduckgo, wikipedia, or http_json.")
    if settings.search_provider == "http_json":
        url = urlsplit(settings.search_base_url)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.password is not None or url.query or url.fragment):
            raise ValueError("AGENTLAB_SEARCH_BASE_URL must be an HTTPS endpoint without credentials, query, or fragment.")
        if not settings.search_api_key.strip() or any(char in settings.search_api_key for char in "\r\n"):
            raise ValueError("AGENTLAB_SEARCH_API_KEY must contain a valid search API key.")
    return settings
