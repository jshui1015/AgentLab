import json
from dataclasses import asdict

from src.llm.actions import ActionParseError, parse_action
from src.llm.client import ModelClient
from src.orchestration.models import Action, Task, ToolResult


SYSTEM_PROMPT = """你是执行任务的 Agent。每次只返回一个 JSON 对象，不要 Markdown 或解释文字。
格式：{"name": "动作名称", "arguments": {}}
允许动作：
- read_file：arguments 必须包含字符串 path，读取任务工作目录中的文本文件。
- write_file：arguments 必须包含字符串 path 和 content。
- run_python：arguments 必须包含字符串 path，执行已有 Python 文件。
- update_file：字符串 path/content，替换已有文件内容。
- delete_file：字符串 path，必须等待人工审批。
- web_search：字符串 query，可选字符串 limit（1至10）。
- fetch_url：字符串 url，可选字符串 max_chars。
- git_commit：字符串 message，可选字符串 paths（JSON字符串数组或逗号分隔路径）。
- git_push：可选字符串 remote/branch，必须等待人工审批；不能自行批准。
- finish：arguments 必须是空对象。只有交付完成才申请结束。
只使用运行时声明已授予的工具。Git工具仅操作独立任务仓库，远端由运行时配置。
审批拒绝或工具失败时根据反馈调整；不要声称未执行的动作已经成功。
路径必须相对于当前任务工作目录。先查看工具执行结果，再决定下一步。
结束时主程序会独立验收结果。"""


class JsonAgent:
    def __init__(self, client: ModelClient, max_format_retries: int = 1):
        if max_format_retries < 0:
            raise ValueError("max_format_retries 不能小于零")
        self.client = client
        self.max_format_retries = max_format_retries
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]
        self._task_id = None

    def next_action(self, task: Task, last_result: ToolResult | None) -> Action:
        if self._task_id is not None and self._task_id != task.id:
            raise ValueError("一个 JsonAgent 实例只能用于一个任务，防止上下文混用")
        self._task_id = task.id
        observation = {
            "task_id": task.id, "goal": task.goal, "status": task.status,
            "input_files": task.input_files, "output_files": task.output_files,
            "last_result": asdict(last_result) if last_result is not None else None,
        }
        self.history.append({"role": "user", "content": json.dumps(observation, ensure_ascii=False)})
        for attempt in range(self.max_format_retries + 1):
            response = self.client.complete([message.copy() for message in self.history])
            self.history.append({"role": "assistant", "content": response})
            try:
                return parse_action(response)
            except ActionParseError as exc:
                if attempt == self.max_format_retries:
                    raise ActionParseError(f"动作解析失败，格式重试次数已用完：{exc}") from exc
                self.history.append({
                    "role": "user",
                    "content": f"格式校验失败：{exc}。请修正并重新返回一个合法动作；尚未执行任何工具。",
                })
        raise AssertionError("unreachable")
