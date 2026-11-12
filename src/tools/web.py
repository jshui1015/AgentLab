from __future__ import annotations

import ipaddress
import json
from html.parser import HTMLParser
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from urllib.request import Request, urlopen

from src.orchestration.models import ToolResult


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


class _DuckDuckGoParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._anchor: dict[str, str] | None = None
        self._in_title = False
        self._in_snippet = False
        self._snippet_result: dict[str, str] | None = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        if tag.lower() == "a" and "result__a" in classes:
            self._anchor = {"title": "", "url": attributes.get("href", ""), "snippet": ""}
            self._in_title = True
        elif "result__snippet" in classes and self.results:
            self._snippet_result = self.results[-1]
            self._in_snippet = True

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._in_title and self._anchor is not None:
            self._in_title = False
            anchor = self._anchor
            if anchor["url"]:
                parsed = urlparse(anchor["url"])
                redirect = parse_qs(parsed.query).get("uddg")
                if redirect:
                    anchor["url"] = unquote(redirect[0])
                self.results.append(anchor)
                self._anchor = None
        elif self._in_snippet and tag.lower() in {"div", "span", "a"}:
            self._in_snippet = False
            self._snippet_result = None

    def handle_data(self, data):
        if self._in_title and self._anchor is not None:
            self._anchor["title"] += data
        elif self._in_snippet and self._snippet_result is not None:
            self._snippet_result["snippet"] += data.strip()


class WebTools:
    """Small standard-library web search and URL fetcher."""

    def __init__(self, timeout: float = 15, max_bytes: int = 2_000_000):
        self.timeout = timeout
        self.max_bytes = max_bytes

    @staticmethod
    def _validate_url(url: str) -> str:
        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL 必须是非空字符串")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("只允许 http 或 https URL")
        if parsed.username or parsed.password:
            raise ValueError("URL 不能包含用户名或密码")
        host = parsed.hostname.lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
            raise ValueError("不允许访问本地或内网地址")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and (address.is_private or address.is_loopback or address.is_link_local
                        or address.is_reserved or address.is_multicast):
            raise ValueError("不允许访问本地或内网地址")
        return url

    def _request(self, url: str) -> tuple[str, bytes]:
        request = Request(url, headers={
            "User-Agent": "AgentLab/1.0 (+https://github.com/jshui1015/AgentLab)",
            "Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.1",
        })
        with urlopen(request, timeout=self.timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            payload = response.read(self.max_bytes + 1)
        if len(payload) > self.max_bytes:
            raise ValueError("网页内容超过大小限制")
        return content_type, payload

    def fetch_url(self, url: str, max_chars: int = 20_000) -> ToolResult:
        started = monotonic()
        try:
            safe_url = self._validate_url(url)
            if type(max_chars) is not int or not 100 <= max_chars <= 100_000:
                raise ValueError("max_chars 必须在 100 到 100000 之间")
            content_type, payload = self._request(safe_url)
            charset = "utf-8"
            lowered = content_type.lower()
            if "charset=" in lowered:
                charset = lowered.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"
            text = payload.decode(charset, errors="replace")
            if "html" in lowered:
                parser = _TextExtractor()
                parser.feed(text)
                text = "\n".join(parser.parts)
            text = text[:max_chars]
            return ToolResult(True, output=text, elapsed=monotonic() - started)
        except (OSError, UnicodeError, ValueError, HTTPError, URLError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def search(self, query: str, limit: int = 5) -> ToolResult:
        started = monotonic()
        try:
            if not isinstance(query, str) or not query.strip():
                raise ValueError("搜索关键词必须是非空字符串")
            if type(limit) is not int or not 1 <= limit <= 10:
                raise ValueError("limit 必须在 1 到 10 之间")
            url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query.strip()})
            _, payload = self._request(url)
            parser = _DuckDuckGoParser()
            parser.feed(payload.decode("utf-8", errors="replace"))
            results = parser.results[:limit]
            return ToolResult(
                True,
                output=json.dumps(results, ensure_ascii=False),
                elapsed=monotonic() - started,
            )
        except (OSError, UnicodeError, ValueError, HTTPError, URLError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)


