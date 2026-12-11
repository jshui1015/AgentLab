from src.observability.recorder import model_request
import json
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


from src.orchestration.activity import activity_step


class ModelAPIError(ValueError):
    """A user-facing API error that contains no credential or raw response body."""


class ModelResponseTruncated(ModelAPIError):
    """Incomplete output must never execute an action."""


class ModelEmptyResponse(ModelAPIError):
    """Successful API response without usable content."""


class ModelBudgetExceeded(ModelAPIError):
    """The local safety budget stopped the request before it reached the provider."""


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

    def complete(self, messages):
        with activity_step("Requesting a response from DeepSeek", category="model"):
            return self._complete(messages)

    def stream_complete(self, messages, on_chunk=None, *, max_tokens=8192):
        with activity_step("Streaming a response from DeepSeek", category="model"):
            return self._stream_complete(messages, on_chunk=on_chunk, max_tokens=max_tokens)

    def complete_json(self, messages):
        with activity_step("Requesting a structured response from DeepSeek", category="model"):
            return self._complete(messages, json_mode=True)

    def retry_truncated_json(self, messages):
        with activity_step("Retrying DeepSeek with a larger output budget", category="model"):
            return self._complete(messages, json_mode=True, max_tokens=16384)

    @model_request('deepseek')
    def _read_response(self, request, timeout):
        with self._opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    @model_request('deepseek')
    def _read_stream(self, request, timeout, on_chunk=None):
        chunks = []
        finish_reason = None
        usage = {}
        with self._opener.open(request, timeout=timeout) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                event = json.loads(payload)
                if isinstance(event.get("usage"), dict):
                    usage = event["usage"]
                choices = event.get("choices") or []
                if not choices or not isinstance(choices[0], dict):
                    continue
                choice = choices[0]
                if choice.get("finish_reason") is not None:
                    finish_reason = choice["finish_reason"]
                delta = choice.get("delta") or {}
                piece = delta.get("content") if isinstance(delta, dict) else None
                if isinstance(piece, str) and piece:
                    chunks.append(piece)
                    if callable(on_chunk):
                        on_chunk(piece)
        return {
            "choices": [{
                "finish_reason": finish_reason or "stop",
                "message": {"role": "assistant", "content": "".join(chunks)},
            }],
            "usage": usage,
        }

    def _stream_complete(self, messages, on_chunk=None, max_tokens=8192):
        payload = {
            "model": self.model, "messages": messages,
            "stream": True,
            "thinking": {"type": "disabled"}, "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        request = Request(
            self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._api_key,
                     "Content-Type": "application/json"}, method="POST",
        )
        try:
            data = self._read_stream(request, self.timeout, on_chunk=on_chunk)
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
        except (TimeoutError, URLError, OSError, HTTPException):
            raise ModelAPIError("DeepSeek 连接失败或超时，请检查网络后重试") from None
        except ModelAPIError:
            raise
        except (ValueError, UnicodeError):
            raise ModelAPIError("DeepSeek 返回了无法读取的流式响应") from None

        choice = data["choices"][0]
        if choice["finish_reason"] != "stop":
            if choice["finish_reason"] == "length":
                raise ModelResponseTruncated("模型响应被输出长度限制截断，本轮未执行工具")
            raise ModelAPIError("模型未正常完成响应，本轮未执行工具")
        content = choice["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ModelEmptyResponse("模型返回了空内容，本轮未执行工具")
        return content

    def _complete(self, messages, json_mode=False, max_tokens=8192):
        payload = {
            "model": self.model, "messages": messages,
            "stream": False,
            "thinking": {"type": "disabled"}, "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        request = Request(
            self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._api_key,
                     "Content-Type": "application/json"}, method="POST",
        )
        try:
            # Structured actions can contain an entire browser artifact. Give
            # that response more time and retry transport failure once before
            # any action has been parsed or executed.
            timeout = max(self.timeout, 90) if json_mode else self.timeout
            try:
                data = self._read_response(request, timeout)
            except HTTPError as transient:
                if not json_mode or transient.code not in {429, 500, 502, 503, 504}:
                    raise
                transient.close()
                data = self._read_response(request, timeout)
            except (TimeoutError, URLError, OSError, HTTPException):
                if not json_mode:
                    raise
                data = self._read_response(request, timeout)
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
        except (TimeoutError, URLError, OSError, HTTPException):
            raise ModelAPIError("DeepSeek 连接失败或超时，请检查网络后重试") from None
        except ModelAPIError:
            # Local preflight rejection is not a provider JSON or transport failure.
            raise
        except (ValueError, UnicodeError):
            raise ModelAPIError("DeepSeek 返回了无法读取的 JSON 响应") from None

        try:
            choice = data["choices"][0]
            if choice["finish_reason"] != "stop":
                if choice["finish_reason"] == "length":
                    raise ModelResponseTruncated("模型响应被输出长度限制截断，本轮未执行工具")
                raise ModelAPIError("模型未正常完成响应，本轮未执行工具")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ModelEmptyResponse("模型返回了空内容，本轮未执行工具")
            if json_mode and content.rstrip().endswith("}"):
                candidate = content.lstrip()
                try:
                    value, end = json.JSONDecoder().raw_decode(candidate)
                except (ValueError, RecursionError):
                    return content
                if isinstance(value, dict) and candidate[end:].strip() == "}":
                    # Keep the original object bytes for the caller's strict schema and duplicate-key checks.
                    return candidate[:end]
            return content
        except (KeyError, IndexError, TypeError):
            raise ModelAPIError("DeepSeek 响应结构不符合 Chat Completions 格式") from None
