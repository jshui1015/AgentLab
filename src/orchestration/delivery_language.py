"""Preserve the language of the original human request across graph stages."""
import re

from src.orchestration.source_policy import original_request


def prose_language(text):
    text = re.sub(r"(?ms)^ *([`~]{3,}).*?^ *\1[^\n]*", "", text)
    text = re.sub(r"https?://[^\s)>]+|`[^`\n]+`", "", text)
    chinese = len(re.findall(r"[\u3400-\u9fff]", text))
    english = len(re.findall(r"[A-Za-z]+", text))
    if chinese >= 12 and chinese > english:
        return "Chinese"
    if english >= 12 and not chinese:
        return "English"
    return None


def expected_language(goal):
    request = original_request(goal)
    matches = re.findall(
        r"(?:\b(?:write|deliver|draft|produce|respond|answer|reply)\b[^.!?\n]{0,55}\bin\s+(English|Chinese)\b)"
        r"|(?:用|以|使用)(中文|英文|英语|汉语)(?:撰写|写|提交|交付|回答|回复)",
        request, re.IGNORECASE,
    )
    if matches:
        name = next(part for part in matches[-1] if part).lower()
        return "English" if name in {"english", "英文", "英语"} else "Chinese"
    # A hand-written task config may be a translated plan rather than a
    # verbatim request. Infer a language only when intake preserved the latter.
    if request != goal:
        return prose_language(request)
    return None
