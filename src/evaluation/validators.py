from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.orchestration.models import Task, ToolResult
from src.tools.files import FileTools


def _read_required(files: FileTools, path: str) -> str:
    result = files.read_file(path)
    if not result.success:
        raise ValueError(f"缺少或无法读取 {path}：{result.error}")
    return result.output


def _word_count(task: Task, files: FileTools) -> None:
    source = _read_required(files, task.input_files[0])
    actual = _read_required(files, task.output_files[0])
    counts = Counter(source.split())
    expected = "# 词频统计\n\n" + "".join(
        f"- {word}: {count}\n" for word, count in sorted(counts.items())
    )
    if actual != expected:
        raise ValueError("词频报告内容不符合验收条件")


def _line_count(task: Task, files: FileTools) -> None:
    source = _read_required(files, task.input_files[0])
    actual = _read_required(files, task.output_files[0])
    expected = f"{len(source.splitlines())}\n"
    if actual != expected:
        raise ValueError("行数结果不符合验收条件")


def _normalize_spaces(task: Task, files: FileTools) -> None:
    source = _read_required(files, task.input_files[0])
    actual = _read_required(files, task.output_files[0])
    expected = "\n".join(" ".join(line.split()) for line in source.splitlines()) + "\n"
    if actual != expected:
        raise ValueError("空格清理结果不符合验收条件")


def _beijing_time(task: Task, files: FileTools) -> None:
    actual = _read_required(files, task.output_files[0])
    if not actual.endswith("\n") or actual.count("\n") != 1:
        raise ValueError("北京时间结果必须是单行并以换行结尾")
    try:
        reported = datetime.strptime(actual.rstrip("\n"), "%Y-%m-%d %H:%M:%S%z")
    except ValueError as exc:
        raise ValueError("北京时间格式必须为 YYYY-MM-DD HH:MM:SS+08:00") from exc
    beijing = timezone(timedelta(hours=8))
    if reported.utcoffset() != timedelta(hours=8):
        raise ValueError("时间必须使用 UTC+08:00 时区")
    difference = abs((datetime.now(beijing) - reported.astimezone(beijing)).total_seconds())
    if difference > 120:
        raise ValueError("输出时间与当前北京时间相差超过 120 秒")


def _deliverables(task, files):
    # Submission check only; final acceptance belongs to the independent Verifier.
    issues = []
    for path in task.output_files:
        result = files.read_file(path)
        if not result.success:
            issues.append(f"{path} (missing or unreadable)")
        elif not result.output.strip():
            issues.append(f"{path} (empty)")
    if issues:
        raise ValueError(
            "Required deliverables incomplete: " + ", ".join(issues)
            + ". Create these declared files before finishing. Generate any required report "
              "with the test data and arguments specified in the task."
        )


VALIDATORS = {
    "agent": _deliverables,
    "word_count": _word_count,
    "line_count": _line_count,
    "normalize_spaces": _normalize_spaces,
    "beijing_time": _beijing_time,
}


def validate_task(task: Task, workspace: Path) -> ToolResult:
    try:
        if task.validator not in VALIDATORS:
            raise ValueError("任务引用了未注册的验证器")
        if not task.output_files:
            raise ValueError("任务缺少输出定义")
        VALIDATORS[task.validator](task, FileTools(workspace))
        return ToolResult(True, output="任务产物验收通过")
    except ValueError as exc:
        return ToolResult(False, error=str(exc))
