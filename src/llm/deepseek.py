import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ModelAPIError(ValueError):
    """A user-facing API error that contains no credential or raw response body."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward an Authorization header to a redirected destination.
        return None


class DeepSeekClient:
    def __init__(self, api_key: str, model: str = "deepseek-flash",
                 base_url: str = "https://api.deepseek.com", timeout: float = 45):
        if not api_key.strip():
            raise ValueError("缺少 LLM_API_KEY，请在本地 .env 中填写")
        if any(character.isspace() for character in api_key):
            raise ValueError("LLM_API_KEY 不应包含空白字符")
        if not model.strip():
            raise ValueError("缺少 LLM_MODEL")
        parsed = urlsplit(base_url)
        if (parsed.scheme != "https" or parsed.netloc not in {
                "api.deepseek.com", "api.deepseek.com:443"
            } or parsed.path.rstrip("/") not in {"", "/v1"}
                or parsed.query or parsed.fragment):
            raise ValueError("DeepSeek 模式的 LLM_BASE_URL 应为 https://api.deepseek.com 或其 /v1 地址")
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self._api_key = api_key
        self.timeout = timeout
        self._opener = build_opener(_NoRedirect())

    def complete(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model, "messages": messages,
            "stream": False, "response_format": {"type": "json_object"},
            "thinking": {"type": "disabled"}, "max_tokens": 2048,
            "temperature": 0.2,
        }
        request = Request(
            self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._api_key,
                     "Content-Type": "application/json"}, method="POST",
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            explanations = {
                400: "请求参数或模型名称不被接受，请检查配置",
                401: "密钥认证失败，请检查本地 LLM_API_KEY",
                402: "账户余额不足",
                429: "请求频率受限，请稍后再试",
                500: "服务内部错误，请稍后再试",
                503: "服务繁忙，请稍后再试",
            }
            message = explanations.get(exc.code, "请求被拒绝，请检查服务状态和配置")
            exc.close()
            raise ModelAPIError(f"DeepSeek HTTP {exc.code}：{message}") from None
        except (TimeoutError, URLError, OSError):
            raise ModelAPIError("DeepSeek 连接失败或超时，请检查网络后重试") from None
        except (ValueError, UnicodeError):
            raise ModelAPIError("DeepSeek 返回了无法读取的 JSON 响应") from None

        try:
            choice = data["choices"][0]
            if choice["finish_reason"] != "stop":
                if choice["finish_reason"] == "length":
                    raise ModelAPIError("模型响应被输出长度限制截断，本轮未执行工具")
                raise ModelAPIError("模型未正常完成响应，本轮未执行工具")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ModelAPIError("模型返回了空内容，本轮未执行工具")
            return content
        except (KeyError, IndexError, TypeError):
            raise ModelAPIError("DeepSeek 响应结构不符合 Chat Completions 格式") from None
