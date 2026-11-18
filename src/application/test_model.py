"""Explicit test-only credentials and bounded DeepSeek transport.

Normal load_settings deliberately ignores NLP_TEST_* configuration.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import monotonic

from src.agents.json_agent import JsonAgent
from src.config import Settings
from src.llm.deepseek import DeepSeekClient, ModelAPIError


@dataclass(frozen=True)
class TestSettings(Settings):
    test_only: bool = True
    test_name: str = "nlp_test"


def load_test_settings(root):
    values = {}
    path = Path(root) / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                if key.strip().startswith("NLP_TEST_"):
                    values[key.strip()] = value.strip().strip("\"'")
    values.update({key: value for key, value in os.environ.items() if key.startswith("NLP_TEST_")})
    if values.get("NLP_TEST_PROVIDER", "deepseek") != "deepseek":
        raise ValueError("This test profile supports DeepSeek only.")
    return TestSettings(agent="deepseek", provider="deepseek",
        base_url=values.get("NLP_TEST_BASE_URL", "https://api.deepseek.com"),
        model=values.get("NLP_TEST_MODEL", "deepseek-flash"),
        api_key=values.get("NLP_TEST_API_KEY", ""), test_name=values.get("NLP_TEST_NAME", "nlp_test"))


class RequestBudget:
    def __init__(self, limit=12, max_output_tokens=2048):
        self.limit = limit
        self.max_output_tokens = max_output_tokens
        self.calls = []
        self.lock = RLock()

    def snapshot(self):
        with self.lock:
            return {"limit": self.limit, "max_output_tokens": self.max_output_tokens,
                    "http_calls": len(self.calls), "calls": [dict(row) for row in self.calls]}


class BoundedTestClient(DeepSeekClient):
    def __init__(self, settings, budget):
        super().__init__(settings.api_key, settings.model, settings.base_url, timeout=45)
        self.budget = budget

    def _complete(self, *args, **kwargs):
        with self.budget.lock:
            if len(self.budget.calls) >= self.budget.limit:
                raise ModelAPIError("测试请求预算已用完；本轮停止，不自动追加调用。")
        return super()._complete(*args, **kwargs)

    def _read_response(self, request, timeout):
        with self.budget.lock:
            if len(self.budget.calls) >= self.budget.limit:
                raise ModelAPIError("测试请求预算已用完；本轮停止，不自动追加调用。")
            row = {"status": "started"}
            self.budget.calls.append(row)
        payload = json.loads(request.data)
        payload["max_tokens"] = min(payload.get("max_tokens", 8192), self.budget.max_output_tokens)
        request.data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        started = monotonic()
        try:
            result = super()._read_response(request, timeout)
        except Exception as exc:
            row.update(status="error", error_type=type(exc).__name__, elapsed_seconds=round(monotonic() - started, 3))
            raise
        usage = result.get("usage", {})
        row.update(status="ok", elapsed_seconds=round(monotonic() - started, 3),
                   prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
        return result


def test_agent_factory(settings, budget=None):
    budget = budget or RequestBudget()
    return lambda *_: JsonAgent(BoundedTestClient(settings, budget))
