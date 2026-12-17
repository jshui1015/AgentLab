"""Read-only views of files declared by the current run and its approval requests."""
import hashlib
import json
from pathlib import Path, PureWindowsPath

from src.application import human_requests, runs
from src.orchestration.artifacts import ARTIFACT_SUFFIXES


def _relative_file(name):
    relative = Path(name)
    windows = PureWindowsPath(name)
    if (relative.is_absolute() or windows.anchor or ".." in windows.parts
            or "\\" in name or ":" in name or relative.suffix.lower() not in ARTIFACT_SUFFIXES):
        return None
    return relative


def _file(root, directory, name):
    relative = _relative_file(name)
    if relative is None:
        return None
    path = directory / relative
    if path.is_relative_to(root) and path.resolve() == path and path.is_file():
        return path
    return None


def read_preview(path):
    with path.open("rb") as stream:
        content = stream.read(1024 * 1024 + 1)
    if len(content) > 1024 * 1024:
        raise ValueError("The file exceeds the 1 MiB preview limit.")
    return content


def _pending_files(root, request):
    if not request or request.get("action_name") != "run_python":
        return {}, None
    encoded = (request.get("action") or {}).get("runtime_binding")
    if not encoded:
        return {}, None
    binding = json.loads(encoded)
    directory = Path(binding["workspace"])
    if not directory.is_absolute() or directory == root or not directory.is_relative_to(root):
        raise ValueError("The approval workspace does not belong to this run.")
    files = {item["path"]: (directory, item["sha256"], binding.get("code_previews", {}).get(item["path"]))
             for item in binding["manifest"] if _relative_file(item["path"]) is not None
             and Path(item["path"]).suffix.lower() == ".py"}
    return files, binding["entry"]


def pending_code(run_id, request, filename=None, *, load_content=True):
    if not request or request.get("action_name") != "run_python":
        return [], None, ""
    root = runs.get_run_workspace(run_id)
    files, entry = _pending_files(root, request)
    if not entry:
        return [], None, "This request has no saved code snapshot."
    entry = filename or entry
    if entry not in files:
        raise ValueError("This file is outside the approval snapshot.")
    if not load_content:
        return list(files), entry, ""
    directory, digest, preview = files[entry]
    try:
        content = _read(root, directory, entry, digest, preview)
    except (OSError, ValueError) as exc:
        content = f"Cannot preview approval code: {exc}"
    return list(files), entry, content


def _read(root, directory, name, digest=None, preview=None):
    # Newer approval records carry the original text. Verify complete copies
    # against the manifest before using them, even if the live file has changed.
    if preview and not preview.get("truncated"):
        text = preview["content"]
        data = text.encode("utf-8")
        if any(hashlib.sha256(raw).hexdigest() == digest for raw in (data, b"\xef\xbb\xbf" + data)):
            return text
    path = _file(root, directory, name)
    if path is None:
        raise ValueError("The file was removed or is outside this workspace.")
    data = read_preview(path)
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("The file changed. Approval will be checked on resume.")
    return data.decode("utf-8-sig")


def workspace_view(run_id, selected=None):
    """Return available choices and the selected file's text for one run."""
    if not run_id:
        return [], None, "", ""
    root = runs.get_run_workspace(run_id)
    saved = runs.read_run_checkpoint(run_id, allow_missing=True)
    if saved is None:
        return [], None, "", "Preparing the task."

    files = {}

    def add(stage, name, directory, *, owner="", request_id="", digest=None, preview=None):
        if not digest and _file(root, directory, name) is None:
            return
        key = json.dumps([run_id, stage, owner, request_id, name], ensure_ascii=False)
        label = f"{stage} · {name}" + (f" · {owner}" if owner else "")
        files[key] = (label, directory, name, digest, preview)

    for name in saved['metadata']['task'].get('input_files', ()):
        add('Input', name, root)

    outputs = saved["metadata"]["task"]["output_files"]
    timing = saved.get("timing") or {}
    succeeded = timing.get("status") == "SUCCEEDED" and timing.get("finished_at")
    stage = "Verified"
    if (root / "graph.json").is_file() or (not succeeded and any(_file(root, root, name) for name in outputs)):
        from src.evaluation.validation_summary import verified
        snapshot = runs.get_run_status(run_id)
        succeeded = snapshot["status"] == "SUCCEEDED"
        if not verified(snapshot):
            stage = "Needs review"
    delivered = set()
    if succeeded:
        for name in outputs:
            if _file(root, root, name):
                add(stage, name, root)
                delivered.add(name)

    pending_paths = set()
    for request in human_requests.list_requests(run_id):
        pending, _ = _pending_files(root, request)
        for name, (directory, digest, preview) in pending.items():
            add("Pending approval", name, directory, owner=request["subtask_id"], request_id=request["id"],
                digest=digest, preview=preview)
            pending_paths.add((directory, name))

    for node in saved["nodes"]:
        if node.get("assigned_agent_id") != "coder" or not node.get("attempt_count"):
            continue
        component = hashlib.sha256(node["id"].encode("utf-8")).hexdigest()
        directory = root / "workspaces" / run_id / component / f"attempt_{node['attempt_count']}" / "coder" / "work"
        for name in node.get("output_files", ()):
            if name not in delivered and (directory, name) not in pending_paths:
                add("Draft", name, directory, owner=node["id"])

    if not files:
        return [], None, "", "Deliverables will appear here."
    if selected not in files:
        selected = next((key for key, item in files.items() if item[2] in delivered and item[1] == root
                         and item[0].startswith(stage)), next(iter(files)))
    _, directory, name, digest, preview = files[selected]
    try:
        content = _read(root, directory, name, digest, preview)
    except (OSError, ValueError) as exc:
        return [(key_data[0], key) for key, key_data in files.items()], selected, "", f"Cannot preview: {exc}"
    return [(key_data[0], key) for key, key_data in files.items()], selected, content, ""
