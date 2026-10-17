from src.orchestration.models import Action, Task, ToolResult


WORD_COUNT_SCRIPT = '''\
from collections import Counter
from pathlib import Path

counts = Counter(Path("input.txt").read_text(encoding="utf-8").split())
lines = ["# 词频统计", ""]
lines.extend(f"- {word}: {count}" for word, count in sorted(counts.items()))
Path("result.md").write_text("\\n".join(lines) + "\\n", encoding="utf-8")
print("已生成 result.md")
'''

LINE_COUNT_SCRIPT = '''\
from pathlib import Path

text = Path("input.txt").read_text(encoding="utf-8")
Path("result.txt").write_text(f"{len(text.splitlines())}\\n", encoding="utf-8")
print("已生成 result.txt")
'''

NORMALIZE_SPACES_SCRIPT = '''\
from pathlib import Path

text = Path("input.txt").read_text(encoding="utf-8")
result = "\\n".join(" ".join(line.split()) for line in text.splitlines()) + "\\n"
Path("result.txt").write_text(result, encoding="utf-8")
print("已生成 result.txt")
'''

BEIJING_TIME_SCRIPT = '''\
from datetime import datetime, timedelta, timezone
from pathlib import Path

beijing = timezone(timedelta(hours=8))
value = datetime.now(beijing).strftime("%Y-%m-%d %H:%M:%S%z")
value = value[:-2] + ":" + value[-2:]
Path("beijing_time.txt").write_text(value + "\\n", encoding="utf-8")
print("已生成 beijing_time.txt")
'''

TASK_SCRIPTS = {
    "word_count": (WORD_COUNT_SCRIPT, "word_count.py"),
    "line_count": (LINE_COUNT_SCRIPT, "line_count.py"),
    "normalize_spaces": (NORMALIZE_SPACES_SCRIPT, "normalize_spaces.py"),
    "beijing_time": (BEIJING_TIME_SCRIPT, "beijing_time.py"),
}


class MockAgent:
    """A deterministic fixture for the word-count task, not an LLM."""

    def __init__(self):
        self._step = 0

    def next_action(self, task: Task, last_result: ToolResult | None) -> Action:
        if last_result is not None and not last_result.success:
            raise ValueError("上一动作失败，Mock Agent 停止执行")
        if task.name not in TASK_SCRIPTS:
            raise ValueError(f"Mock Agent 不支持任务：{task.name}")
        script, path = TASK_SCRIPTS[task.name]
        actions = []
        if task.input_files:
            actions.append(Action("read_file", {"path": task.input_files[0]}))
        actions.extend([
            Action("write_file", {"path": path, "content": script}),
            Action("run_python", {"path": path}),
            Action("finish"),
        ])
        if self._step >= len(actions):
            raise ValueError("Mock Agent 已完成所有动作")
        action = actions[self._step]
        self._step += 1
        return action
