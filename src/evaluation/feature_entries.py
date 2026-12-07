"""Validated user-facing routes declared for a web delivery."""
import re
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import quote, unquote, urlsplit


def normalize_feature_path(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError("Feature entry path must be a non-empty local path")
    raw = value.strip()
    if raw == "/":
        return "/"
    parsed = urlsplit(raw)
    if (parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or "?" in raw or "#" in raw
            or raw.startswith("//") or "\\" in raw):
        raise ValueError("Feature entry path must stay on the application origin")
    decoded = parsed.path
    for _ in range(3):
        next_path = unquote(decoded)
        if next_path == decoded:
            break
        decoded = next_path
    if any(char in decoded for char in '<>{}'):
        raise ValueError('Feature entry must be a concrete navigable URL, not a route template; select an existing resource link from the home page')
    if (not decoded or decoded.startswith("//") or "\\" in decoded
            or any(ord(char) < 32 or ord(char) == 127 for char in decoded)
            or "?" in decoded or "#" in decoded):
        raise ValueError("Feature entry path contains unsafe URL characters")
    segments = decoded.lstrip("/").split("/")
    if (not segments or any(not item or item in {".", ".."} for item in segments)
            or urlsplit(decoded).scheme):
        raise ValueError("Feature entry path must name a non-root application route")
    return "/" + "/".join(quote(item, safe="-._~") for item in segments)


def validate_feature_entries(value, outputs=None):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 12:
        raise ValueError("feature_entries must be an array of at most 12 entries")
    output_paths = set(outputs or ())
    entries = []
    seen_paths = set()
    for index, item in enumerate(value):
        if not isinstance(item, dict) or set(item) - {
                "name", "path", "purpose", "visible_text", "implementation_files"}:
            raise ValueError(f"feature_entries[{index}] has an invalid shape")
        if not {"name", "path", "purpose"} <= set(item):
            raise ValueError(f"feature_entries[{index}] requires name, path, and purpose")
        name, purpose = item["name"], item["purpose"]
        if (not isinstance(name, str) or not name.strip() or len(name.strip()) > 120
                or not isinstance(purpose, str) or not purpose.strip() or len(purpose.strip()) > 500):
            raise ValueError(f"feature_entries[{index}] name and purpose must be bounded text")
        path = normalize_feature_path(item["path"])
        if path in seen_paths:
            raise ValueError("feature_entries paths must be unique")
        seen_paths.add(path)
        visible_text = item.get("visible_text", [name.strip()])
        # Optional text omitted as null/[] has the same default as an absent
        # field. A single string is an unambiguous one-item declaration.
        if visible_text is None or visible_text == []:
            visible_text = [name.strip()]
        elif isinstance(visible_text, str):
            visible_text = [visible_text]
        elif isinstance(visible_text, dict) and visible_text and all(
                isinstance(text,str) for text in visible_text.values()):
            visible_text = list(visible_text.values())
        if (not isinstance(visible_text, list) or not 1 <= len(visible_text) <= 6
                or any(not isinstance(text, str) or not text.strip() or len(text.strip()) > 200
                       for text in visible_text)):
            raise ValueError(f"feature_entries[{index}].visible_text must be an array of 1–6 non-empty strings, each at most 200 characters; omit it to check the page name")
        implementation_files = item.get("implementation_files", [])
        if (not isinstance(implementation_files, list)
                or any(not isinstance(path, str) or not path for path in implementation_files)):
            raise ValueError(f"feature_entries[{index}].implementation_files must be output paths")
        for file_path in implementation_files:
            posix = PurePosixPath(file_path)
            windows = PureWindowsPath(file_path)
            if (posix.is_absolute() or windows.is_absolute() or windows.drive
                    or "\\" in file_path or ".." in posix.parts
                    or output_paths and file_path not in output_paths):
                raise ValueError(f"feature_entries[{index}] references a non-output implementation file")
        if len(implementation_files) != len(set(implementation_files)):
            raise ValueError(f"feature_entries[{index}].implementation_files must be unique")
        entries.append({
            "name": name.strip(),
            "path": path,
            "purpose": purpose.strip(),
            "visible_text": [text.strip() for text in visible_text],
            "implementation_files": list(implementation_files),
        })
    return entries


def requires_feature_entries(goal, outputs):
    text = goal or ""
    web_request = bool(re.search(
        r"\b(?:web app(?:lication)?|website|web page|dashboard|front[- ]end)\b"
        r"|网页|网站|网页应用|前端页面|浏览器页面|仪表盘",
        text, re.IGNORECASE,
    ))
    html_delivery = any(PurePosixPath(path).suffix.lower() == ".html" for path in outputs)
    web_assets = any(
        PurePosixPath(path).suffix.lower() in {".css", ".js"}
        or "templates" in PurePosixPath(path).parts[:-1]
        for path in outputs
    )
    page_delivery = html_delivery and bool(re.search(r"\bpage\b|页面", text, re.IGNORECASE))
    document_delivery = bool(re.search(r"\b(?:slides?|decks?|presentations?)\b|幻灯片|演示文稿", text, re.IGNORECASE))
    return web_request or page_delivery or (web_assets and not document_delivery)
