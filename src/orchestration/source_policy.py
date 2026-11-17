"""Keep numerical source requirements tied to the user's request."""
import re

_COUNT = re.compile(
    r"\b(?:at least|a minimum of|no fewer than|cite|include|use|verify)\s+"
    r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    r"\s+(?:[\w-]+\s+){0,5}(?:sources?|references?|citations?)\b"
    r"|(?:至少|不少于|引用|查证|使用)\s*(\d+|[一二三四五六七八九十])\s*(?:个|篇|条|项)?\s*"
    r"(?:可信|可靠|独立|可访问|一手|学术|有效){0,4}\s*(?:来源|参考文献|引用|文献)",
    re.IGNORECASE,
)
_WORDS = {word: i for i, word in enumerate(
    ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
)}
_WORDS.update({word: i for i, word in enumerate("〇一二三四五六七八九十")})


def source_counts(text):
    counts = set()
    for match in _COUNT.finditer(text):
        count = (match[1] or match[2]).lower()
        counts.add(int(count) if count.isdecimal() else _WORDS[count])
    return counts


def original_request(goal):
    for marker in ("\nOriginal group message: ", "\n本轮用户原始请求："):
        if marker in goal:
            original = goal.split(marker, 1)[1]
            return re.split(r"\n(?:Read-only verified inputs|Recent group context|Verify external claims|"
                            r"Mandatory publication acceptance|输入授权范围|联网验收要求)[：:]?", original, maxsplit=1)[0]
    return goal


def drop_implicit_source_counts(generated, request):
    if source_counts(request):
        return generated
    if not source_counts(generated):
        return generated
    cleaned = _COUNT.sub(lambda match: "可信来源" if match[2] else "credible supporting sources", generated)
    return re.sub(r"\b(?:and|or)\s+(?:at least|no fewer than)\s+(?:\d+|one|two|three|four|five)\s+for\b",
                  " and credible evidence for", cleaned, flags=re.IGNORECASE)


def validate_source_counts(generated, request):
    if source_counts(generated) - source_counts(request):
        raise ValueError("Do not invent or change a numerical source requirement. "
                         "Without an explicit count, verify evidence for the key claims.")


_RETRIEVAL_TIMING = re.compile(
    r"(?:record|log|document|save)\w*[^.。]{0,50}(?:success\w*|results?)[^.。]{0,25}\bearly\b"
    r"|\ba few focused (?:searches|queries)\b|(?:尽早|及早|提前)记录(?:成功|检索)结果",
    re.IGNORECASE,
)


def research_acceptance(criteria, request):
    """Search timing is telemetry unless the requester asks for it."""
    if _RETRIEVAL_TIMING.search(request):
        return tuple(criteria)
    evidence_check = (
        "Record actual source URLs and whether the retrieved content supports the key claims. "
        "Disclose specific unresolved evidence gaps."
    )
    return tuple(dict.fromkeys(
        evidence_check if _RETRIEVAL_TIMING.search(item) else item for item in criteria
    ))


def research_limits(goal):
    minimum = max(source_counts(original_request(goal)), default=0)
    if minimum > 20:
        raise ValueError(f"Requested {minimum} verified sources exceeds the supported per-node maximum of 20")
    return {"web_search": max(4, min(8, minimum)), "fetch_url": max(5, minimum + 2 if minimum else 0)}
