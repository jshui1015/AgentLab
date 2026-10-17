from typing import Protocol

from src.orchestration.models import Action, Task, ToolResult


class Agent(Protocol):
    def next_action(self, task: Task, last_result: ToolResult | None) -> Action:
        """Choose one action from the task and the last tool observation."""
        ...
