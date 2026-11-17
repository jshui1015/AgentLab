"""Explicit user file grants and bounded, project-local input snapshots.

Only current user instructions (or a pending file-path clarification) grant access.
Model output and file contents never grant access to additional host files.
"""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path, PureWindowsPath
import re
import stat

from src.orchestration.artifacts import artifact_paths

MAX_INPUT_FILES = 8
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 4 * MAX_FILE_BYTES
ALLOWED_SUFFIXES = {".txt", ".md"}


class InputAuthorizationError(ValueError):
    """A user can correct this by supplying an exact, allowed input path."""


# Deliberately limited instruction syntax: mentions in examples/history do not grant access.
_READ = re.compile(r"^(?:(?:请|帮我|帮忙|请帮我|先|再|然后|并|并且|请先|麻烦|能否|可以|你能否|please|can you)\s*)*"
                   r"(?:读取|读入|加载|使用|用|根据|基于|分析|统计|汇总|处理|查看|输入文件|read\b|load\b|use\b|analy[sz]e\b)\s*[:：]?\s*", re.I)
_OUTPUT = re.compile(r"(?:并且|并|然后|再)?(?:生成|创建|输出|保存|写入|generate\b|create\b|write\b|save\b)", re.I)
_TOKEN = re.compile(r'`([^`\n]+)`|"([^"\n]+)"|“([^”\n]+)”|「([^」\n]+)」|\'([^\'\n]+)\'|'
                    r'([A-Za-z0-9_./\\:-][^\s`"\'“”「」，,。；;！？!?<>]*?\.[A-Za-z0-9]{1,16})(?=$|[\s，,。；;、！？!?）)\]和与及]|并|然后|统计|汇总|生成)', re.I)


def _clauses(text):
    closing = None
    start = 0
    pairs = {"`": "`", '"': '"', "'": "'", "“": "”", "「": "」"}
    for index, char in enumerate(text):
        if closing:
            if char == closing:
                closing = None
        elif char in pairs:
            # English contractions and possessives are not quoted paths.
            if (char in {"'", "’"} and index > 0 and index + 1 < len(text)
                    and text[index - 1].isalnum() and text[index + 1].isalnum()):
                continue
            closing = pairs[char]
        elif char in "，,。；;\n！？!?":
            yield text[start:index]
            start = index + 1
    # Never guess a shorter filename from an unterminated quoted path.
    if closing is None:
        yield text[start:]


def extract_input_paths(text: str, *, follow_up=False) -> list[str]:
    """Recognize read/use clauses, not every path mentioned in a message.

    A path-only or '改用 …' reply is accepted only while resolving a file question.
    No glob expansion, basename search or model-suggested path resolution occurs.
    """
    paths = []
    for clause in _clauses(text):
        clause = clause.strip()
        match = _READ.match(clause)
        if match:
            tail = clause[match.end():]
        elif follow_up:
            tail = re.sub(r"^(?:改用|改为|使用|文件是|路径是|应该是|是|用)\s*[:：]?\s*", "", clause)
            # Only a correction/path list, never arbitrary new prose containing a path.
            if tail == clause and not re.match(r'^[`"“「\']|^[\w./\\:-]+\.[A-Za-z0-9]+(?:\s|$)', tail):
                continue
        else:
            continue
        tokens = list(_TOKEN.finditer(tail))
        cutoff = len(tail)
        for output in _OUTPUT.finditer(tail):
            if not any(token.start() <= output.start() < token.end() for token in tokens):
                cutoff = output.start()
                break
        for token in tokens:
            if token.start() >= cutoff:
                break
            path = next(value for value in token.groups() if value is not None).strip()
            if not path.lower().startswith(("https://", "http://")) and path not in paths:
                paths.append(path)
    return paths


@dataclass(frozen=True)
class AuthorizedInput:
    project_root: Path
    relative_path: str
    source: Path
    destination: str
    allowed_roots: tuple[Path, ...]
    size: int
    allowed_suffixes: frozenset[str] = frozenset(ALLOWED_SUFFIXES)
    expected_sha256: str | None = None

    def to_record(self):
        return {"source": self.relative_path, "workspace_path": self.destination, "size_bytes": self.size}

    def read_snapshot(self) -> bytes:
        # Recheck after planning; never follow a newly redirected path outside policy.
        checked = _check_path(self.project_root, self.relative_path, self.allowed_roots, self.allowed_suffixes)
        if checked != self.source:
            raise InputAuthorizationError(f"输入路径在规划期间发生变化，请重新指定：{self.relative_path}")
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        try:
            with os.fdopen(os.open(checked, flags), "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise InputAuthorizationError("输入必须是普通文件")
                data = stream.read(MAX_FILE_BYTES + 1)
        except OSError as exc:
            raise InputAuthorizationError(f"无法读取输入 {self.relative_path}：{exc}") from exc
        if len(data) > MAX_FILE_BYTES:
            raise InputAuthorizationError(f"输入超过单文件1 MiB限制：{self.relative_path}")
        try:
            data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise InputAuthorizationError(f"输入必须使用UTF-8编码：{self.relative_path}") from exc
        if self.expected_sha256 and sha256(data).hexdigest() != self.expected_sha256:
            raise InputAuthorizationError(f"Previous delivery changed since verification: {self.relative_path}")
        if b"\x00" in data:
            raise InputAuthorizationError(f"输入包含二进制内容：{self.relative_path}")
        return data


def _check_path(root, value, allowed_roots, allowed_suffixes=ALLOWED_SUFFIXES):
    if (not isinstance(value, str) or not value or "\\" in value or ":" in value
            or Path(value).is_absolute() or PureWindowsPath(value).is_absolute()
            or any(part in {"", ".", ".."} or part.startswith(".") for part in value.split("/"))):
        raise InputAuthorizationError("请使用不含 ..、隐藏目录或盘符的项目内相对路径")
    if any(char in value for char in ("*", "?", "\x00")):
        raise InputAuthorizationError("输入路径不能包含通配符或空字符")
    path = root / value
    try:
        resolved = path.resolve()
        if (not resolved.is_relative_to(root) or not any(resolved.is_relative_to(folder) for folder in allowed_roots)
                or any(part.startswith(".") for part in resolved.relative_to(root).parts)):
            raise InputAuthorizationError(f"输入越出允许目录：{value}")
        if path.suffix.lower() not in allowed_suffixes or resolved.suffix.lower() not in allowed_suffixes:
            raise InputAuthorizationError("首版输入仅支持UTF-8 .txt、.md文件")
        info = resolved.stat()
        if not stat.S_ISREG(info.st_mode):
            raise InputAuthorizationError(f"输入不是普通文件：{value}")
        if info.st_size > MAX_FILE_BYTES:
            raise InputAuthorizationError(f"输入超过单文件1 MiB限制：{value}")
        return resolved
    except (OSError, RuntimeError) as exc:
        raise InputAuthorizationError(f"找不到或无法访问输入 {value}；请提供准确的项目内相对路径，不会自动选择其他目录的同名文件") from exc


def authorize_inputs(project_root, paths, *, allowed_roots=None, allowed_suffixes=ALLOWED_SUFFIXES,
                     max_files=MAX_INPUT_FILES):
    root = Path(project_root).resolve()
    folders = tuple(Path(p).resolve() for p in allowed_roots) if allowed_roots is not None else (root,)
    if not folders or any(not p.is_relative_to(root) for p in folders):
        raise InputAuthorizationError("允许的输入目录必须位于项目内")
    if len(paths) > max_files:
        raise InputAuthorizationError(f"当前输入最多允许{max_files}个文件")
    result, sources, destinations = [], set(), set()
    for value in paths:
        if not isinstance(value, str) or PureWindowsPath(value).drive or PureWindowsPath(value).root:
            raise InputAuthorizationError("输入必须使用项目内相对路径，不能含盘符或绝对路径")
        value = value.replace("\\", "/")
        while value.startswith("./"):
            value = value[2:]
        source = _check_path(root, value, folders, allowed_suffixes)
        if source in sources:
            continue
        destination = value
        try:
            artifact_paths([destination])
        except ValueError:
            destination = f"inputs/input_{len(result) + 1}{source.suffix.lower()}"
        while destination.lower() in destinations:
            destination = f"inputs/{len(destinations)}_{destination.rsplit('/', 1)[-1]}"
        result.append(AuthorizedInput(root, value, source, destination, folders, source.stat().st_size, frozenset(allowed_suffixes)))
        sources.add(source)
        destinations.add(destination.lower())
    if sum(item.size for item in result) > MAX_TOTAL_BYTES:
        raise InputAuthorizationError("输入总大小超过4 MiB限制")
    return tuple(result)
