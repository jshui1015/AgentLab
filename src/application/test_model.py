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
from src.llm.deepseek import DeepSeekClient, ModelBudgetExceeded
from src.orchestration.activity import model_call_phase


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
    def __init__(self, limit=12, max_output_tokens=2048, *, byte_cap=None,
                 reserve_final_requests=0, reserve_final_bytes=0):
        if not 0 <= reserve_final_requests < limit:
            raise ValueError("Final-verifier request reserve must be below the total request limit")
        if (reserve_final_bytes < 0 or (byte_cap is None and reserve_final_bytes)
                or (byte_cap is not None and not reserve_final_bytes < byte_cap)):
            raise ValueError("Final-verifier byte reserve must be below the total input limit")
        self.limit = limit
        self.max_output_tokens = max_output_tokens
        self.byte_cap = byte_cap
        self.reserve_final_requests = reserve_final_requests
        self.reserve_final_bytes = reserve_final_bytes
        self.input_bytes = 0
        self.rejected_before_http = 0
        self.calls = []
        self.lock = RLock()

    def claim(self, size):
        phase = model_call_phase.get()
        with self.lock:
            reserved = phase != "final_verifier"
            if len(self.calls) >= self.limit:
                reason = "本地测试请求预算已用完"
            elif self.byte_cap is not None and self.input_bytes + size > self.byte_cap:
                reason = "本地测试请求体字节预算已用完"
            elif reserved and len(self.calls) >= self.limit - self.reserve_final_requests:
                reason = "本地测试剩余请求已为最终验收保留"
            elif (reserved and self.byte_cap is not None
                  and self.input_bytes + size > self.byte_cap - self.reserve_final_bytes):
                reason = "本地测试剩余请求体字节已为最终验收保留"
            else:
                self.input_bytes += size
                row = {"status": "started", "phase": phase, "request_body_bytes": size}
                self.calls.append(row)
                return row
            self.rejected_before_http += 1
            raise ModelBudgetExceeded(reason + "；未发送 API 请求。")

    def snapshot(self):
        with self.lock:
            return {"limit": self.limit, "max_output_tokens": self.max_output_tokens,
                    "http_calls": len(self.calls), "calls": [dict(row) for row in self.calls],
                    "input_bytes": self.input_bytes, "input_byte_cap": self.byte_cap,
                    "rejected_before_http": self.rejected_before_http,
                    "reserve_final_requests": self.reserve_final_requests,
                    "reserve_final_bytes": self.reserve_final_bytes}


class BoundedTestClient(DeepSeekClient):
    def __init__(self, settings, budget):
        super().__init__(settings.api_key, settings.model, settings.base_url, timeout=45)
        self.budget = budget

    def _read_response(self, request, timeout):
        payload = json.loads(request.data)
        payload["max_tokens"] = min(payload.get("max_tokens", 8192), self.budget.max_output_tokens)
        request.data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        row = self.budget.claim(len(request.data))
        started = monotonic()
        try:
            result = super()._read_response(request, timeout)
        except Exception as exc:
            with self.budget.lock:
                row.update(status="error", error_type=type(exc).__name__, elapsed_seconds=round(monotonic() - started, 3))
            raise
        usage = result.get("usage", {})
        with self.budget.lock:
            row.update(status="ok", elapsed_seconds=round(monotonic() - started, 3),
                       prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
        return result


def test_agent_factory(settings, budget=None):
    budget = budget or RequestBudget()
    return lambda *_: JsonAgent(BoundedTestClient(settings, budget))
