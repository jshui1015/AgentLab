"""Small, typed output conventions. Never store free-form instructions as rules."""

import re
from pathlib import PurePosixPath

TAG = r"\[[A-Za-z][A-Za-z0-9_-]{0,47}\]"
FOOTER = r"[A-Za-z][A-Za-z0-9_-]{0,31}: [A-Za-z0-9_-]{1,48}"
REUSE = re.compile(
    r"沿用|沿袭|照旧|按(?:照)?(?:以前|之前|上次|原来|既定)|"
    r"\b(?:reuse|follow|keep|use|match|same as)\b.{0,48}\b(?:prior|previous|last|existing|established|house|usual)\b",
    re.I,
)
RESET = re.compile(
    r"不再|不要沿用|禁止沿用|取消|弃用|忽略|不沿用|无需沿用|"
    r"\b(?:ignore|discard|forget|without|do not reuse|don't reuse)\b",
    re.I,
)
QUOTE = r"""['"‘’“”]"""
LABEL = re.compile(rf"(?:\btag\b|标签)\s*[:：]?\s*{QUOTE}?({TAG})", re.I)
END = re.compile(rf"(?:footer(?: line)?|页脚|末行)\s*[:：]?\s*{QUOTE}({FOOTER}){QUOTE}", re.I)
PERCENT = re.compile(
    r"percentage.{0,50}signed two[- ]decimal.{0,25}parenthes|"
    r"百分比.{0,40}(?:符号|正负).{0,24}两位小数.{0,24}括号",
    re.I,
)


def valid(rules):
    if not isinstance(rules, dict) or not rules or set(rules) - {"line_tag", "footer", "percent_change"}:
        return False
    patterns = {"line_tag": TAG, "footer": FOOTER, "percent_change": "signed_2dp_parentheses"}
    return all(isinstance(v, str) and re.fullmatch(patterns[k], v) for k, v in rules.items())


def verified_rules(request, artifacts):
    """Require one unambiguous reviewed document and exact evidence for each rule."""
    if len(artifacts) != 1 or RESET.search(request):
        return None
    name, content = next(iter(artifacts.items()))
    if (
        not isinstance(name, str)
        or not isinstance(content, str)
        or PurePosixPath(name).suffix.lower() not in {".md", ".txt"}
    ):
        return None
    rules = {}
    tag = next(reversed(list(LABEL.finditer(request))), None)
    if tag and any(line.rstrip().endswith(tag[1]) for line in content.splitlines()):
        rules["line_tag"] = tag[1]
    footer = next(reversed(list(END.finditer(request))), None)
    if footer and content.strip().splitlines()[-1:] == [footer[1]]:
        rules["footer"] = footer[1]
    if PERCENT.search(request) and re.search(r"\([+-]\d+\.\d{2}%\)", content):
        rules["percent_change"] = "signed_2dp_parentheses"
    if not rules:
        return None
    # Validate *before* graph checkpointing, not just at SQLite insertion.
    from .store import _text

    try:
        if any(_text(value, "convention", 240) != value for value in (name, *rules.values())):
            return None
    except ValueError:
        return None
    return {"output": name, "rules": rules}


def reuse_output(request, outputs):
    if not outputs or len(outputs) != 1 or not REUSE.search(request) or RESET.search(request):
        return None
    return outputs[0]


def applicable(rules, request):
    """Explicit current formatting always wins over a historical field."""
    overrides = {
        "footer": r"footer|页脚|末行",
        "line_tag": r"\btag\b|标签",
        "percent_change": r"decimal|小数|百分比|percent",
    }
    return {k: v for k, v in rules.items() if not re.search(overrides[k], request, re.I)}


def describe(rules):
    message = "Previously reviewed output format. Current instructions take priority. Recompute all figures."
    if "line_tag" in rules:
        message += f" End each summary line with the exact tag {rules['line_tag']}."
    if "footer" in rules:
        message += (
            f" Use this exact standalone last line unchanged, even across periods: '{rules['footer']}'."
        )
    if "percent_change" in rules:
        message += " Show percentage changes with explicit sign, two decimals and parentheses."
    return message


TOOLS = ("read_file", "read_files", "write_file", "update_file", "run_python")


def valid_steps(steps):
    return isinstance(steps, list) and 2 <= len(steps) <= 8 and all(step in TOOLS for step in steps)


def procedure(events):
    steps = []
    for event in events:
        action = event.get("action")
        if event.get("status") == "SUCCEEDED" and action in TOOLS and steps[-1:] != [action]:
            steps.append(action)
    return steps if valid_steps(steps) else []


def user_requirements(task):
    """Prefer original user language over planning instructions."""
    request = getattr(task, "original_user_request", "") or task.goal
    answers = [
        row["answer"]
        for row in getattr(task, "clarifications", ())
        if isinstance(row, dict) and isinstance(row.get("answer"), str)
    ]
    return "\n".join([request, *answers])
