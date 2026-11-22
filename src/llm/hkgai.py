"""HKGAI teacher gateway: Bearer-authenticated Chat Completions adapter."""
from src.observability.recorder import model_request
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from src.llm.deepseek import ModelAPIError, _NoRedirect
from src.orchestration.activity import activity_step


# Backward-compatible names for provider-independent retry conditions.
from src.llm.deepseek import ModelResponseTruncated as HKGAIResponseTruncated
from src.llm.deepseek import ModelEmptyResponse as HKGAIEmptyResponse


class HKGAIClient:
    def __init__(self, api_key, model="t2_hkgai-v3_fp8_1m_e7",
                 base_url="https://api1.hkgai.net/v1", timeout=90, max_tokens=8192):
        if type(max_tokens) is not int or max_tokens < 1:
            raise ValueError("max_tokens 必须为正整数")
        if not api_key.strip() or any(c.isspace() for c in api_key):
            raise ValueError("请在本地 .env 填写有效的 HKGAI API Key")
        if not model.strip():
            raise ValueError("缺少 HKGAI 模型名称")
        parsed = urlsplit(base_url)
        if (parsed.scheme != "https" or parsed.netloc not in {"api1.hkgai.net", "api1.hkgai.net:443"}
                or parsed.path.rstrip("/") != "/v1" or parsed.query or parsed.fragment):
            raise ValueError("HKGAI 地址必须为 https://api1.hkgai.net/v1")
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model, self._api_key, self.timeout = model, api_key, timeout
        self.max_tokens = max_tokens
        self._opener = build_opener(_NoRedirect())

    def complete(self, messages):
        with activity_step("Requesting a response from HKGAI", category="model"):
            return self._complete(messages)

    def complete_json(self, messages):
        with activity_step("Requesting a structured response from HKGAI", category="model"):
            return self._complete(messages, json_mode=True)

    def retry_truncated_json(self, messages):
        budget = max(self.max_tokens, 16384)
        with activity_step(f"Retrying HKGAI · Output budget {budget} tokens", category="model"):
            return self._complete(messages, json_mode=True, max_tokens=budget)

    @model_request('hkgai')
    def _read_response(self, request):
        with self._opener.open(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode('utf-8'))

    def _complete(self, messages, json_mode=False, *, max_tokens=None):
        # Keep the legacy payload by default; structured callers explicitly opt into JSON mode.
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "max_tokens": max_tokens if max_tokens is not None else self.max_tokens,
                   "temperature": 0.2}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        request = Request(self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          headers={"Authorization": "Bearer " + self._api_key,
                                   "Content-Type": "application/json"}, method="POST")
        try:
            data = self._read_response(request)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            raise ModelAPIError(f"HKGAI HTTP {code}：请检查密钥、模型、额度和服务状态") from None
        except (TimeoutError, URLError, OSError):
            raise ModelAPIError("HKGAI 连接失败或超时") from None
        except (ValueError, UnicodeError):
            raise ModelAPIError("HKGAI 返回了无法读取的 JSON") from None
        try:
            choice = data["choices"][0]
            reason = choice["finish_reason"]
            if reason == "length":
                raise HKGAIResponseTruncated("HKGAI 响应被长度限制截断，本轮未执行工具")
            if reason != "stop":
                raise ModelAPIError("HKGAI 响应未正常结束，本轮未执行工具")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise HKGAIEmptyResponse("HKGAI 返回空内容，本轮未执行工具")
            return content
        except (KeyError, IndexError, TypeError):
            raise ModelAPIError("HKGAI 响应不符合 Chat Completions 格式") from None
