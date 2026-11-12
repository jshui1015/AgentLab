"""HKGAI teacher gateway: Bearer-authenticated Chat Completions adapter."""
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from src.llm.deepseek import ModelAPIError, _NoRedirect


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
        # Avoid DeepSeek-specific thinking and optional JSON-mode parameters.
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "max_tokens": self.max_tokens, "temperature": 0.2}
        request = Request(self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          headers={"Authorization": "Bearer " + self._api_key,
                                   "Content-Type": "application/json"}, method="POST")
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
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
            if choice["finish_reason"] != "stop":
                raise ModelAPIError("HKGAI 响应未正常结束或被截断，本轮未执行工具")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ModelAPIError("HKGAI 返回空内容，本轮未执行工具")
            return content
        except (KeyError, IndexError, TypeError):
            raise ModelAPIError("HKGAI 响应不符合 Chat Completions 格式") from None
