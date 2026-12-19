"""Discover published test reports and local run snapshots without starting a run."""
from dataclasses import dataclass
import re

from src.application import runs
from src.application.run_review import TERMINAL
from src.observability.redaction import redact

GROUPS = ("FinalTest", "Mid_Test", "Other reports", "Local runs")
MAX_BYTES = 8 * 1024 * 1024
VERDICTS = {
    "DELIVERY_READY": "Verified", "VERIFICATION_PASSED": "Verified",
    "EXECUTION_SUCCEEDED": "Execution only", "PARTIALLY_VERIFIED": "Partial",
    "FAILED": "Failed", "IN_PROGRESS": "In progress",
}


@dataclass(frozen=True)
class Report:
    key: str
    group: str
    title: str
    verdict: str
    run_id: str = ""
    date: str = ""
    source: str = ""


def _safe(path):
    root = runs.PROJECT_ROOT.resolve()
    try:
        return path.is_relative_to(root) and path.resolve() == path and path.is_file()
    except (OSError, RuntimeError):
        return False


def read_document(path):
    if not _safe(path):
        raise ValueError("Report unavailable.")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Report exceeds the preview limit.")
    return data.decode("utf-8-sig")


def _archive(path, group, title):
    source = path.relative_to(runs.PROJECT_ROOT.resolve()).as_posix()
    try:
        text = read_document(path)
    except (ValueError, OSError):
        return Report(source, group, title, "Unavailable")
    verdict, identity, date = "Reference", "", ""
    if path.suffix == ".html":
        status = re.search(r'Delivery\s*<span[^>]*data-state="([A-Z_]+)"', text)
        verdict = VERDICTS.get(status[1], "Unclassified") if status else "Unclassified"
        run = re.search(r"Run ([0-9a-f]{32}) · (\d{4}-\d{2}-\d{2})", text)
        if run:
            identity, date = run.groups()
    return Report(source, group, title, verdict, identity, date, source)


def _archive_rows(root):
    deliveries = root / "deliverables"
    final = deliveries / "FinalTest"
    packages = {p.parent.name for p in (root / "FinalTest").glob("*/02_task.md") if _safe(p)}
    packages.update(p.parent.name for p in final.glob("*/report.html") if _safe(p))
    for name in sorted(packages):
        title = name.replace("_", " ").title()
        path = final / name / "report.html"
        if _safe(path):
            yield _archive(path, GROUPS[0], title)
        else:
            yield Report("missing/" + name, GROUPS[0], title, "Missing")
    for path in sorted(deliveries.glob("**/report.html")):
        if not path.is_relative_to(final) and _safe(path):
            yield _archive(path, GROUPS[2], path.parent.name)
    docs = root / "docs"
    midterm = [p for p in sorted(deliveries.glob("*/**/evidence/midterm-test-results.md")) if _safe(p)]
    for path in midterm or [docs / "midterm-test-results.md"]:
        if _safe(path):
            yield _archive(path, GROUPS[1], "Midterm reference runs · " + path.relative_to(root).parts[1])
    for path in sorted(docs.glob("midtest-*.md"), reverse=True):
        if _safe(path):
            yield _archive(path, GROUPS[1], path.stem.replace("-", " ").title())
    # Index the written evaluation notes and suite summaries, excluding raw
    # evidence, uploaded files and arbitrary Markdown in task workspaces.
    notes = set(docs.glob("*-20[0-9][0-9][0-9][0-9][0-9][0-9].md"))
    notes.update(docs / name for name in ("test-results-summary.md", "scoped-tests-validation.md",
                                          "role3-validation.md"))
    for path in sorted(notes, key=lambda p: (p.stem[-8:], p.name), reverse=True):
        if _safe(path) and not path.name.startswith("midtest-"):
            yield _archive(path, GROUPS[2], path.stem.replace("-", " ").title())
    for path in sorted((docs / "evidence").glob("*/README.md")):
        if _safe(path) and path.parent.name != "midterm-deliverables":
            yield _archive(path, GROUPS[2], path.parent.name.replace("-", " ").title())
    for path in sorted(deliveries.glob("*/REPAIR_RESULT.json")):
        if _safe(path):
            yield _archive(path, GROUPS[2], "Repair result · " + path.parent.name[:15])


def _local_rows(root):
    folder = root / "runs"
    if folder.is_symlink():
        return
    for path in folder.glob("*/checkpoint.sqlite"):
        identity = path.parent.name
        if not re.fullmatch("[a-f0-9]{32}", identity) or not _safe(path):
            continue
        try:
            saved = runs.read_run_checkpoint(identity)
            task = saved.get("metadata", {}).get("task")
            timing = saved.get("timing") or {}
            if not task or (path.parent / "graph.json").is_symlink():
                continue
            if timing.get("status") not in TERMINAL and not (path.parent / "graph.json").is_file():
                continue
            snapshot = runs.get_run_status(identity)
            if snapshot["status"] not in TERMINAL:
                continue
            title = str(task.get("name") or ", ".join(task.get("output_files") or []) or "Task")
            yield Report("local/" + identity, GROUPS[3], redact(title)[:70] + " · " + identity[:8],
                         VERDICTS.get(snapshot["delivery_status"], "Unclassified"),
                         identity, str(timing.get("started_at") or "")[:10])
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue


def catalog():
    root = runs.PROJECT_ROOT.resolve()
    return [*_archive_rows(root), *sorted(_local_rows(root), key=lambda row: row.date, reverse=True)]


def search(rows, group, verdict, query):
    needle = (query or "").casefold().strip()
    return [row for row in rows if group in ("All", row.group)
            and verdict in ("All", row.verdict)
            and needle in f"{row.group} {row.title} {row.run_id} {row.source}".casefold()]


def document(row):
    # Rows come from the server-side catalog. Never take a path from a browser.
    if not row.source:
        raise ValueError("This entry has no archived document.")
    return read_document(runs.PROJECT_ROOT.resolve() / row.source)
