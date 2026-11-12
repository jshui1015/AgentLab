from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from src.orchestration.models import utc_now
from src.tools.files import FileTools


_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_ALLOWED_SUFFIXES = frozenset({".md", ".txt", ".py"})


def _safe_component(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_COMPONENT.fullmatch(value) or ".." in value:
        raise ValueError(f"{label} 只能包含字母、数字、点、下划线和短横线")
    return value


@dataclass(frozen=True)
class WorkspacePaths:
    task_id: str
    subtask_id: str
    actor_id: str
    attempt: int
    root: Path
    work: Path
    inputs: Path
    published: Path
    manifest: Path

    def to_record(self) -> dict:
        record = asdict(self)
        return {key: str(value) if isinstance(value, Path) else value
                for key, value in record.items()}


@dataclass(frozen=True)
class PublishedArtifact:
    id: str
    task_id: str
    subtask_id: str
    actor_id: str
    attempt: int
    relative_path: str
    sha256: str
    size: int
    created_at: str
    source_path: str

    def to_record(self) -> dict:
        return asdict(self)


class WorkspaceManager:
    """Create isolated task/subtask/attempt workspaces and hand off artifacts."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def open_workspace(
        self,
        task_id: str,
        subtask_id: str | None,
        attempt: int,
        actor_id: str,
        *,
        directory_id: str | None = None,
    ) -> WorkspacePaths:
        task = _safe_component(task_id, "task_id")
        subtask = subtask_id or "task"
        if not isinstance(subtask, str) or not subtask.strip():
            raise ValueError("subtask_id 必须是非空字符串")
        component = _safe_component(directory_id if directory_id is not None else subtask, "subtask_id")
        actor = _safe_component(actor_id, "actor_id")
        if type(attempt) is not int or attempt < 1 or attempt > 1000:
            raise ValueError("attempt 必须是 1 到 1000 之间的整数")
        root = self.root / task / component / f"attempt_{attempt}" / actor
        work = root / "work"
        inputs = work / "inputs"
        published = root / "published"
        for directory in (work, inputs, published):
            directory.mkdir(parents=True, exist_ok=True)
        return WorkspacePaths(
            task_id=task,
            subtask_id=subtask,
            actor_id=actor,
            attempt=attempt,
            root=root,
            work=work,
            inputs=inputs,
            published=published,
            manifest=root / "artifacts.json",
        )

    def _assert_managed(self, workspace: WorkspacePaths) -> None:
        if not workspace.root.resolve().is_relative_to(self.root):
            raise ValueError("工作区不属于当前 WorkspaceManager")

    def _destination(self, base: Path, relative_path: str) -> Path:
        if not isinstance(relative_path, str) or not relative_path.strip():
            raise ValueError("目标路径必须是非空字符串")
        path = Path(relative_path)
        if path.is_absolute() or path.drive or ".." in path.parts:
            raise ValueError("目标路径必须是安全相对路径")
        if path.suffix.lower() not in _ALLOWED_SUFFIXES:
            raise ValueError("只允许 .md、.txt 和 .py 文件")
        target = (base / path).resolve()
        if not target.is_relative_to(base.resolve()) or target == base.resolve():
            raise ValueError("目标路径越出工作区")
        return target

    @staticmethod
    def _input_destination(relative_path: str) -> str:
        path = Path(relative_path)
        if path.parts and path.parts[0].lower() == "inputs":
            path = Path(*path.parts[1:])
        return path.as_posix()

    def stage_inputs(
        self,
        workspace: WorkspacePaths,
        input_refs,
    ) -> tuple[str, ...]:
        """Copy declared inputs into a write-protected workspace/inputs folder.

        ``input_refs`` may be a mapping of destination -> source, or an iterable
        of source paths whose basenames become destinations.
        """
        self._assert_managed(workspace)
        if isinstance(input_refs, dict):
            items = list(input_refs.items())
        else:
            items = [(Path(source).name, source) for source in input_refs]

        staged = []
        for destination, source in items:
            source_path = Path(source).expanduser().resolve()
            if not source_path.is_file():
                raise ValueError(f"输入文件不存在：{source_path}")
            if source_path.suffix.lower() not in _ALLOWED_SUFFIXES:
                raise ValueError("输入文件只允许 .md、.txt 和 .py")
            destination = self._input_destination(str(destination))
            target = self._destination(workspace.inputs, destination)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
            shutil.copyfile(source_path, temporary)
            os.replace(temporary, target)
            target.chmod(stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
            staged.append(target.relative_to(workspace.work).as_posix())
        return tuple(staged)

    def publish_artifacts(
        self,
        workspace: WorkspacePaths,
        output_paths,
    ) -> tuple[PublishedArtifact, ...]:
        self._assert_managed(workspace)
        files = FileTools(workspace.work, read_only_paths=(workspace.inputs,))
        artifacts: list[PublishedArtifact] = []
        seen = set()
        for relative_path in output_paths:
            if relative_path in seen:
                continue
            seen.add(relative_path)
            source = files.resolve_path(relative_path)
            files._check_extension(source)
            if not source.is_file():
                raise ValueError(f"声明产物不存在：{relative_path}")
            target = self._destination(workspace.published, relative_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
            shutil.copyfile(source, temporary)
            os.replace(temporary, target)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            artifacts.append(PublishedArtifact(
                id=uuid4().hex,
                task_id=workspace.task_id,
                subtask_id=workspace.subtask_id,
                actor_id=workspace.actor_id,
                attempt=workspace.attempt,
                relative_path=Path(relative_path).as_posix(),
                sha256=digest,
                size=target.stat().st_size,
                created_at=utc_now(),
                source_path=str(target),
            ))

        manifest = self.load_manifest(workspace)
        manifest["artifacts"].extend(item.to_record() for item in artifacts)
        manifest["updated_at"] = utc_now()
        self._write_manifest(workspace, manifest)
        return tuple(artifacts)

    def load_manifest(self, workspace: WorkspacePaths) -> dict:
        if not workspace.manifest.exists():
            return {"version": 1, "artifacts": [], "invalidated": []}
        data = json.loads(workspace.manifest.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("产物清单格式错误或版本不支持")
        data.setdefault("artifacts", [])
        data.setdefault("invalidated", [])
        return data

    def invalidate_artifacts(self, workspace: WorkspacePaths, artifact_ids) -> None:
        self._assert_managed(workspace)
        targets = set(artifact_ids)
        manifest = self.load_manifest(workspace)
        existing = {item["id"] for item in manifest["artifacts"]}
        missing = targets - existing
        if missing:
            raise ValueError(f"产物不存在：{sorted(missing)}")
        invalidated = set(manifest["invalidated"])
        invalidated.update(targets)
        manifest["invalidated"] = sorted(invalidated)
        manifest["updated_at"] = utc_now()
        self._write_manifest(workspace, manifest)

    def stage_artifact(
        self,
        workspace: WorkspacePaths,
        artifact: PublishedArtifact | dict,
        destination: str | None = None,
    ) -> str:
        self._assert_managed(workspace)
        record = artifact.to_record() if isinstance(artifact, PublishedArtifact) else dict(artifact)
        artifact_id = record.get("id")
        if artifact_id:
            for owner in self.root.rglob("artifacts.json"):
                data = json.loads(owner.read_text(encoding="utf-8"))
                if artifact_id in data.get("invalidated", []):
                    raise ValueError("该产物已失效，不能交接")
                for item in data.get("artifacts", []):
                    if item.get("id") == artifact_id:
                        return self.stage_inputs(
                            workspace,
                            {destination or item["relative_path"]: item["source_path"]},
                        )[0]
            raise ValueError("找不到指定产物")
        source = record.get("source_path")
        relative = destination or record.get("relative_path")
        if not source or not relative:
            raise ValueError("产物交接需要 source_path 和 relative_path")
        return self.stage_inputs(workspace, {relative: source})[0]

    def _write_manifest(self, workspace: WorkspacePaths, manifest: dict) -> None:
        workspace.manifest.parent.mkdir(parents=True, exist_ok=True)
        temporary = workspace.manifest.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, workspace.manifest)
