from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4


@dataclass
class Task:
    goal: str
    workspace: Path
    name: str = "ad_hoc"
    input_files: tuple[str, ...] = ()
    output_files: tuple[str, ...] = ()
    validator: str = ""
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "PENDING"


@dataclass(frozen=True)
class Action:
    name: str
    arguments: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    success: bool
    output: str = ""
    error: str = ""
    elapsed: float = 0.0
