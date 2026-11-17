from __future__ import annotations

import http.client
from dataclasses import replace
import ipaddress
import json
import os
import socket
import xml.etree.ElementTree as ET
import re
from datetime import date
from html import unescape
from html.parser import HTMLParser
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlparse, urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPHandler, HTTPSHandler, ProxyHandler

from src.orchestration.models import ToolResult


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.main_parts: list[str] = []
        self._main_depth = 0
        self.links: list[str] = []
        self.absolute_links: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"main", "article"}:
            self._main_depth += 1
        if tag.lower() == "a" and not self._skip:
            href = dict(attrs).get("href")
            if href:
                # Long reference articles have many internal anchors before
                # their citations. Keep a separate budget for absolute links.
                links = self.absolute_links if href.startswith(("https://", "http://", "//")) else self.links
                if len(links) < 500:
                    links.append(href)
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"main", "article"} and self._main_depth:
            self._main_depth -= 1
        if tag.lower() in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())
            if self._main_depth:
                self.main_parts.append(data.strip())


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


def encode_web_url(url: str) -> str:
    """Encode an HTTP URL for transport while preserving existing escapes."""
    parts = urlsplit(url)
    return urlunsplit((
        parts.scheme, parts.netloc.encode("idna").decode("ascii"),
        quote(parts.path, safe="/%:@!$&'()*+,;="),
        quote(parts.query, safe="/?%:@!$&'()*+,;=[]"),
        "",
    ))


class _SafeRedirect(HTTPRedirectHandler):
    def __init__(self, allow_fake_ip=None, approved_url=None):
        super().__init__()
        self.allow_fake_ip = allow_fake_ip
        self.approved_url = approved_url

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if request is not None and request.has_header("Authorization"):
            raise ValueError("Authenticated search endpoint redirects are disabled.")
        if self.approved_url is not None:
            from src.tools.permission_policy import normalize_url
            if normalize_url(newurl) != self.approved_url:
                raise ValueError("重定向超出批准的具体 URL 范围")
        WebTools._validate_url(newurl, resolve=True, allow_fake_ip=self.allow_fake_ip)
        return super().redirect_request(request, fp, code, msg, headers, encode_web_url(newurl))


def _is_public_address(value):
    address = ipaddress.ip_address(value)
    return address.is_global and not address.is_multicast and not address.is_reserved


def _public_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    """Connect to an already checked address; do not resolve the host again."""
    host, port = address
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses or not all(_is_public_address(info[4][0]) for info in addresses):
        raise ValueError("禁止连接解析到非公开网络的地址")
    last_error = None
    for family, kind, protocol, _, target in addresses:
        connection = socket.socket(family, kind, protocol)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                connection.settimeout(timeout)
            if source_address:
                connection.bind(source_address)
            connection.connect(target)
            return connection
        except OSError as exc:
            last_error = exc
            connection.close()
    raise last_error or OSError("无法连接公开目标")


class _PublicHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _public_connection


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _public_connection


class _PublicHTTPHandler(HTTPHandler):
    def http_open(self, request):
        return self.do_open(_PublicHTTPConnection, request)


class _PublicHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(_PublicHTTPSConnection, request, context=self._context)


_QUERY_STOP = frozenset(
    "a an and are as at by find for from how in is of on or results search the to what with years".split()
)


def relevant_search_rows(query, rows):
    """Use result text to discard unrelated pages before reporting success."""
    query = query.casefold()
    site = re.search(r"\bsite:([a-z0-9.-]+)", query)
    query = re.sub(r"\bsite:[a-z0-9.-]+", "", query)
    words = set(re.findall(r"[a-z][a-z0-9]+", query)) - _QUERY_STOP
    phrases = re.findall(r"[\u3400-\u9fff]{2,}", query)
    chinese = {phrase[i:i + 2] for phrase in phrases for i in range(len(phrase) - 1)}
    candidates = []
    for row in rows:
        hostname = urlsplit(row["url"]).hostname or ""
        if site and hostname != site[1] and not hostname.endswith("." + site[1]):
            continue
        text = (row["title"] + " " + row["snippet"] + " " + unquote(row["url"])).casefold()
        overlap = len(words.intersection(re.findall(r"[a-z][a-z0-9]+", text)))
        chinese_overlap = sum(piece in text for piece in chinese)
        if (overlap >= min(3, max(1, (len(words) + 2) // 3))
                or chinese_overlap >= min(2, max(1, len(chinese)))
                or not (words or chinese)):
            candidates.append(row)
    return candidates


class WebTools:
    """Small standard-library web search and URL fetcher."""

    @property
    def supports_alternate_search(self):
        return self.search_provider in {"bing", "duckduckgo"}

    def __init__(self, timeout: float = 15, max_bytes: int = 5_000_000, search_provider="bing", allow_fake_ip=None,
                 *, search_base_url="", search_api_key=""):
        if search_provider not in {"bing", "duckduckgo", "wikipedia", "http_json"}:
            raise ValueError("未知搜索提供方")
        self.allow_fake_ip = allow_fake_ip
        self.search_provider = search_provider
        self.search_base_url = search_base_url
        self._search_api_key = search_api_key
        self.timeout = timeout
        self.max_bytes = max_bytes

    @staticmethod
    def _validate_url(url: str, *, resolve=False, allow_fake_ip=None) -> str:
        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL 必须是非空字符串")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("只允许 http 或 https URL")
        if parsed.username or parsed.password:
            raise ValueError("URL 不能包含用户名或密码")
        host = parsed.hostname.lower().rstrip(".")
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
            raise ValueError("不允许访问本地或内网地址")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and (address.is_private or address.is_loopback or address.is_link_local
                        or address.is_reserved or address.is_multicast):
            raise ValueError("不允许访问本地或内网地址")
        if resolve:
            addresses = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            if allow_fake_ip is None:
                allow_fake_ip = os.getenv("AGENTLAB_WEB_ALLOW_FAKE_IP", "0") == "1"
            def public_or_proxy(info):
                resolved = ipaddress.ip_address(info[4][0])
                return _is_public_address(resolved) or (allow_fake_ip and resolved.version == 4
                    and resolved in ipaddress.ip_network("198.18.0.0/15"))
            if not addresses or not all(public_or_proxy(info) for info in addresses):
                raise ValueError("不允许访问解析到本地或内网的地址")
        return url

    def _request(self, url: str, *, approved_url=None, search_token=None) -> tuple[str, bytes]:
        strict = approved_url is not None
        if strict:
            from src.tools.permission_policy import normalize_url
            if normalize_url(url) != approved_url:
                raise ValueError("抓取 URL 与单次批准范围不匹配")
        self._validate_url(url, resolve=True, allow_fake_ip=False if strict else self.allow_fake_ip)
        request = Request(encode_web_url(url), headers={
            "User-Agent": "AgentLab/1.0 (+https://github.com/jshui1015/AgentLab)",
            "Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.1",
        })
        if search_token is not None:
            if urlparse(url).scheme != "https" or not search_token:
                raise ValueError("Authenticated search requires an HTTPS endpoint and API key.")
            request.add_unredirected_header("Authorization", f"Bearer {search_token}")
            request.add_header("Accept", "application/json")
        handlers = ([ProxyHandler({}), _PublicHTTPHandler(), _PublicHTTPSHandler(),
                     _SafeRedirect(False, approved_url)] if strict else [_SafeRedirect(self.allow_fake_ip)])
        with build_opener(*handlers).open(request, timeout=self.timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            payload = response.read(self.max_bytes + 1)
        if len(payload) > self.max_bytes:
            raise ValueError("网页内容超过大小限制")
        return content_type, payload

    def fetch_url(self, url: str, max_chars: int = 20_000, *, approved_url=None) -> ToolResult:
        result, _ = self.fetch_page(url, max_chars, approved_url=approved_url)
        return result

    def fetch_page(self, url: str, max_chars: int = 20_000, *, approved_url=None):
        started = monotonic()
        try:
            safe_url = self._validate_url(url)
            if type(max_chars) is not int or not 100 <= max_chars <= 100_000:
                raise ValueError("max_chars 必须在 100 到 100000 之间")
            content_type, payload = (self._request(safe_url, approved_url=approved_url) if approved_url is not None
                                     else self._request(safe_url))
            charset = "utf-8"
            lowered = content_type.lower()
            if "charset=" in lowered:
                charset = lowered.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"
            text = payload.decode(charset, errors="replace")
            links = []
            if "html" in lowered:
                parser = _TextExtractor()
                parser.feed(text)
                main = "\n".join(parser.main_parts)
                text = main if len(main) >= 200 else "\n".join(parser.parts)
                links = [urljoin(safe_url, href) for href in (*parser.links, *parser.absolute_links)]
            text = text[:max_chars]
            return ToolResult(True, output=text, elapsed=monotonic() - started), links
        except (OSError, UnicodeError, LookupError, ValueError, ET.ParseError, HTTPError, URLError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started), []

    def fetch_for_research(self, url: str, max_chars: int) -> ToolResult:
        result, links = self.fetch_page(url, max_chars)
        candidates = {}
        source_host = urlsplit(url).hostname or ""
        source_is_wiki = source_host == "wikipedia.org" or source_host.endswith(".wikipedia.org")
        for link in links:
            try:
                parsed = urlsplit(link)
                if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                        or parsed.password
                        or parsed.path.lower().endswith((".pdf", ".zip", ".png", ".jpg", ".svg"))):
                    continue
                self._validate_url(link)
            except ValueError:
                continue
            clean = parsed._replace(fragment="").geturl()
            if clean.rstrip("/") == url.rstrip("/") or clean in candidates:
                continue
            path = unquote(parsed.path).casefold()
            external_home = source_is_wiki and parsed.hostname != source_host and path in {"", "/"}
            if source_is_wiki and (parsed.hostname == "wikipedia.org" or parsed.hostname.endswith(".wikipedia.org")):
                continue
            if external_home and (parsed.query or parsed.hostname.endswith((".wikimedia.org", ".wikidata.org"))):
                continue
            if not external_home and not re.search(
                    r"press|announcement|release|quarterly|annual|financial|report|news|research|"
                    r"technology|product|policy|holding|fact.?sheet|data.?download", path):
                continue
            score = (4 * bool(re.search(r"20[2-3]\d|quarterly|annual|press-release", path)) +
                     2 * bool(re.search(r"release|results|report|announcement", path)) +
                     int(parsed.hostname == source_host) + 5 * external_home +
                     8 * bool(re.search(r"holding|fact.?sheet|data.?download", path)))
            candidates[clean] = score
        ranked = sorted(candidates, key=candidates.get, reverse=True)
        return replace(result, discovered_links=tuple(ranked[:12]))

    def search_relevant(self, query: str, limit: int = 5) -> ToolResult:
        """Try another keyless provider after empty, failed or off-topic results."""
        if self.search_provider == "http_json":
            providers = ("http_json",)
        else:
            preferred = self.search_provider if self.search_provider != "wikipedia" else "bing"
            providers = tuple(dict.fromkeys((preferred, "bing", "duckduckgo", "wikipedia")))
        errors = []
        elapsed = 0.0
        for provider in providers:
            result = self.search(query, limit=max(limit, 8), provider=provider)
            elapsed += result.elapsed
            if result.success:
                rows = relevant_search_rows(query, json.loads(result.output))
                if rows:
                    return ToolResult(True, output=json.dumps(rows[:limit], ensure_ascii=False), elapsed=elapsed)
            errors.append(f"{provider}: {result.error or 'no relevant results'}")
        return ToolResult(False, error="; ".join(errors), elapsed=elapsed)

    def search(self, query: str, limit: int = 5, *, alternate: bool = False,
               provider: str | None = None) -> ToolResult:
        started = monotonic()
        try:
            if not isinstance(query, str) or not query.strip():
                raise ValueError("搜索关键词必须是非空字符串")
            if type(limit) is not int or not 1 <= limit <= 10:
                raise ValueError("limit 必须在 1 到 10 之间")
            backend = provider or self.search_provider
            if backend == "wikipedia" and not alternate:
                return self._search_wikipedia(query.strip(), limit, started)
            if backend == "http_json":
                return self._search_json(query.strip(), limit, started)
            if (backend == "bing") != alternate:
                url = "https://cn.bing.com/search?" + urlencode({"q": query.strip(), "format": "rss"})
            else:
                url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query.strip()})
            _, payload = self._request(url)
            if payload.lstrip().startswith(b"<?xml") or b"<rss" in payload[:200]:
                document = ET.fromstring(payload)
                results = [{"title": item.findtext("title", ""), "url": item.findtext("link", ""),
                            "snippet": item.findtext("description", "")}
                           for item in document.findall("./channel/item")][:limit]
            else:
                # Keep compatibility with the earlier DuckDuckGo HTML provider.
                parser = _DuckDuckGoParser()
                parser.feed(payload.decode("utf-8", errors="replace"))
                results = parser.results[:limit]
            if not results:
                return ToolResult(False, error="The search provider returned no readable results. It may be rate-limiting or blocking requests.", elapsed=monotonic() - started)
            return ToolResult(
                True,
                output=json.dumps(results, ensure_ascii=False),
                elapsed=monotonic() - started,
            )
        except (OSError, UnicodeError, LookupError, ValueError, ET.ParseError, HTTPError, URLError) as exc:
            return ToolResult(False, error=str(exc), elapsed=monotonic() - started)

    def search_hkust_news(self, query, limit=5):
        """Discover article URLs from the university index, never treat it as article evidence."""
        index = "https://hkust.edu.hk/news/listing"
        result, links = self.fetch_page(index)
        if not result.success:
            return result
        terms = set(re.findall(r"[a-z0-9]+", query.lower()))
        terms -= {"hkust", "site", "edu", "hk", "news", "latest", "recent", "official"}
        candidates = []
        seen = set()
        for url in links:
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc != "hkust.edu.hk" or parts.query:
                continue
            match = re.fullmatch(r"/news/([a-z0-9]+(?:-[a-z0-9]+)+)", parts.path)
            if not match or match[1] == "hkust-in-the-media":
                continue
            key = encode_web_url(url)
            if key in seen:
                continue
            seen.add(key)
            words = match[1].split("-")
            score = len(terms.intersection(words))
            candidates.append((score, {
                "url": key, "title": " ".join(words),
                "snippet": "Candidate discovered on the official HKUST news index. Fetch the article to verify its details.",
                "discovery_url": index,
            }))
        candidates.sort(key=lambda item: item[0], reverse=True)
        if not candidates:
            return ToolResult(False, error="The official HKUST news index returned no readable article links.",
                              elapsed=result.elapsed)
        return ToolResult(True, output=json.dumps([row for _, row in candidates[:limit]], ensure_ascii=False),
                          elapsed=result.elapsed)

    def search_papers(self, query, limit, date_range=None):
        """Return paper-level metadata from Crossref's public works endpoint."""
        started = monotonic()
        try:
            params = {"query.bibliographic": query, "rows": limit}
            filters = []
            if date_range:
                filters.extend(f"{edge}-pub-date:{day}" for edge, day in zip(("from", "until"), date_range))
            if filters:
                params["filter"] = ",".join(filters)
            _, payload = self._request("https://api.crossref.org/works?" + urlencode(params))
            results = []
            for item in json.loads(payload)["message"]["items"]:
                titles = item.get("title") or []
                doi = item.get("DOI", "")
                kind = item.get("type")
                if not titles or not re.fullmatch(r"10\.\d{4,}/\S+", doi) or kind not in {
                    "journal-article", "proceedings-article", "posted-content"
                }:
                    continue
                parts = (item.get("published") or {}).get("date-parts", [[]])[0]
                published = date(*parts).isoformat() if len(parts) == 3 else None
                if date_range and (not published or not date_range[0] <= published <= date_range[1]):
                    continue
                authors = [" ".join(filter(None, [author.get("given"), author.get("family")]))
                           or author.get("name", "") for author in item.get("author", [])]
                metadata = {"published": published, "type": kind, "authors": authors,
                            "venue": ", ".join(item.get("container-title", [])), "doi": doi}
                abstract = unescape(re.sub(r"<[^>]*>", " ", item.get("abstract") or ""))[:2500]
                url = encode_web_url("https://doi.org/" + quote(doi, safe="/"))
                results.append({"title": titles[0], "url": url, "snippet": abstract, "metadata": metadata})
            if not results:
                return ToolResult(False, error="Crossref returned no matching paper records.", elapsed=monotonic() - started)
            return ToolResult(True, output=json.dumps(results, ensure_ascii=False), elapsed=monotonic() - started)
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            return ToolResult(False, error=f"Crossref search failed: {exc}", elapsed=monotonic() - started)

    def _search_wikipedia(self, query, limit, started):
        language = "zh" if re.search(r"[\u3400-\u9fff]", query) else "en"
        base = f"https://{language}.wikipedia.org"
        params = urlencode({"action": "query", "list": "search", "srsearch": query,
                            "format": "json", "srlimit": limit})
        _, payload = self._request(f"{base}/w/api.php?{params}")
        document = json.loads(payload)
        rows = document.get("query", {}).get("search") if isinstance(document, dict) else None
        if not isinstance(rows, list):
            raise ValueError("Wikipedia search returned an invalid response.")
        results = []
        for row in rows[:limit]:
            if not isinstance(row, dict) or type(row.get("pageid")) is not int:
                continue
            title, snippet = row.get("title"), row.get("snippet", "")
            if isinstance(title, str) and isinstance(snippet, str):
                results.append({"title": title, "url": f"{base}/?curid={row['pageid']}",
                                "snippet": unescape(re.sub(r"<[^>]*>", "", snippet))})
        if not results:
            return ToolResult(False, error="Wikipedia search returned no usable results.", elapsed=monotonic()-started)
        return ToolResult(True, output=json.dumps(results, ensure_ascii=False), elapsed=monotonic()-started)

    def _search_json(self, query, limit, started):
        url = self.search_base_url + "?" + urlencode({"q": query, "limit": limit})
        try:
            _, payload = self._request(url, search_token=self._search_api_key)
            data = json.loads(payload)
            rows = data.get("results") if isinstance(data, dict) else None
            if not isinstance(rows, list) or any(
                not isinstance(row, dict) or any(not isinstance(row.get(key), str) for key in ("title", "url", "snippet"))
                for row in rows
            ):
                raise ValueError("Invalid search response.")
            results = []
            for row in rows:
                try:
                    self._validate_url(row["url"])
                except ValueError:
                    continue
                results.append({key: row[key] for key in ("title", "url", "snippet")})
                if len(results) == limit:
                    break
            if results:
                return ToolResult(True, output=json.dumps(results, ensure_ascii=False), elapsed=monotonic() - started)
            error = "Search API returned no usable results."
        except HTTPError as exc:
            error = {401: "Search API authentication failed.", 403: "Search API access denied.",
                     429: "Search API rate limit reached."}.get(exc.code, f"Search API returned HTTP {exc.code}.")
        except TimeoutError:
            error = "Search API timed out."
        except OSError as exc:
            error = ("Search API timed out." if isinstance(getattr(exc, "reason", None), TimeoutError)
                     else "Could not connect to the search API.")
        except (UnicodeError, ValueError):
            error = "Search API response is invalid or the endpoint was rejected."
        return ToolResult(False, error=error, elapsed=monotonic() - started)


