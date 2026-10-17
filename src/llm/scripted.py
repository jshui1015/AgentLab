import json
from collections.abc import Iterable

from src.agents.mock import TASK_SCRIPTS


class ScriptedClient:
    """Offline response fixture: no network, API key, or model inference."""

    def __init__(self, responses: Iterable[str]):
        self._responses = iter(responses)

    def complete(self, messages: list[dict[str, str]]) -> str:
        try:
            return next(self._responses)
        except StopIteration as exc:
            raise ValueError("模拟响应已用完") from exc


def task_client(task_name: str, input_path: str = "input.txt") -> ScriptedClient:
    if task_name not in TASK_SCRIPTS:
        raise ValueError(f"没有任务 {task_name} 的模拟响应")
    script, script_path = TASK_SCRIPTS[task_name]
    responses = []
    if input_path:
        responses.append(json.dumps(
            {"name": "read_file", "arguments": {"path": input_path}},
            ensure_ascii=False,
        ))
    responses.extend([
        json.dumps({"name": "write_file", "arguments": {
            "path": script_path, "content": script,
        }}, ensure_ascii=False),
        json.dumps({"name": "run_python", "arguments": {"path": script_path}}),
        '{"name": "finish", "arguments": {}}',
    ])
    return ScriptedClient(responses)


def word_count_client() -> ScriptedClient:
    return task_client("word_count")
