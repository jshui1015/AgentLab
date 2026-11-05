from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4


PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Preserve the existing direct script entry point.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.base import Agent
from src.agents.json_agent import JsonAgent
from src.agents.mock import MockAgent
from src.config import Settings, load_settings
from src.llm.actions import ActionParseError, validate_action
from src.llm.deepseek import DeepSeekClient
from src.llm.hkgai import HKGAIClient
from src.llm.scripted import task_client
from src.orchestration.models import Action, Task, ToolResult
from src.orchestration.tasks import load_task_definition, prepare_workspace
from src.evaluation.validators import validate_task
from src.sandbox.runner import DockerRunner
from src.tools.files import FileTools


def create_agent(mode: str, settings: Settings, task_name: str = "word_count") -> Agent:
    if mode == "mock":
        return MockAgent()
    if mode == "json-mock":
        return JsonAgent(task_client(task_name, "" if task_name == "beijing_time" else "input.txt"))
    if mode == "hkgai":
        if settings.provider != "hkgai":
            raise ValueError("HKGAI 模式需要 LLM_PROVIDER=hkgai 或 AI_REVIEW_* 配置")
        return JsonAgent(HKGAIClient(settings.api_key,
            model=settings.model or "t2_hkgai-v3_fp8_1m_e7",
            base_url=settings.base_url or "https://api1.hkgai.net/v1"))
    if mode != "deepseek":
        raise ValueError("未知 Agent 模式")
    if settings.provider != "deepseek":
        raise ValueError("DeepSeek 模式需要在 .env 中设置 LLM_PROVIDER=deepseek")
    return JsonAgent(DeepSeekClient(
        api_key=settings.api_key, model=settings.model or "deepseek-flash",
        base_url=settings.base_url or "https://api.deepseek.com",
    ))


def execute_action(action: Action, files: FileTools, runner: DockerRunner,
                   task: Task | None = None) -> ToolResult:
    try:
        validate_action(action)
    except ActionParseError as exc:
        return ToolResult(False, error=str(exc))
    if action.name == "finish":
        if task is None:
            return ToolResult(False, error="finish 缺少任务上下文")
        return validate_task(task, files.workspace)

    if action.name == "read_file":
        return files.read_file(action.arguments["path"])
    if action.name == "write_file":
        return files.write_file(**action.arguments)
    return runner.run_python(files.workspace, action.arguments["path"])


def run_demo(task: Task, agent: Agent | None = None, runner=None, max_steps: int = 6,
             recover_tool_errors: bool = False, require_python: bool = True) -> dict:
    agent = agent if agent is not None else MockAgent()
    runner = runner if runner is not None else DockerRunner()
    files = FileTools(task.workspace)
    task.status = "RUNNING"
    events = []
    last_result = None
    started = time.monotonic()
    error = ""

    for step in range(1, max_steps + 1):
        try:
            action = agent.next_action(task, last_result)
            if not isinstance(action, Action):
                raise ValueError("Agent 必须返回 Action")
            if action.name == "finish" and require_python and not any(
                event["action"] == "run_python" and event["result"]["success"]
                for event in events
            ):
                last_result = ToolResult(False, error="任务要求实际执行 Python，尚无成功执行记录")
            else:
                last_result = execute_action(action, files, runner, task)
        except (OSError, ValueError, TypeError) as exc:
            error = str(exc)
            break
        events.append({"step": step, "action": action.name, "result": asdict(last_result)})
        print(f"[{step}] {action.name}: {'OK' if last_result.success else 'FAILED'}")
        if not last_result.success:
            error = last_result.error
            if recover_tool_errors:
                continue
            break
        if action.name == "finish":
            task.status = "SUCCEEDED"
            error = ""
            break
    else:
        error = f"达到动作次数上限：{max_steps}"

    if task.status != "SUCCEEDED":
        task.status = "FAILED"
    summary = {
        "task_id": task.id, "task_name": task.name, "goal": task.goal,
        "validator": task.validator, "input_files": task.input_files,
        "output_files": task.output_files, "status": task.status,
        "agent_type": type(agent).__name__,
        "elapsed": time.monotonic() - started, "error": error, "events": events,
    }
    (files.workspace / "run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentLab 通用单 Agent 任务入口")
    parser.add_argument("--run-root", type=Path, default=PROJECT_ROOT / "runs")
    parser.add_argument("--agent", choices=["mock", "json-mock", "deepseek", "hkgai"], default=None)
    parser.add_argument("--task", type=Path,
                        default=PROJECT_ROOT / "tasks" / "word_count.json")
    args = parser.parse_args()
    try:
        settings = load_settings(PROJECT_ROOT)
        definition = load_task_definition(args.task, PROJECT_ROOT)
        mode = args.agent or settings.agent
        agent = create_agent(mode, settings, definition.name)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if mode == "hkgai":
        print(f"Agent 模式：hkgai（真实 API，模型：{settings.model or 't2_hkgai-v3_fp8_1m_e7'}）")
    elif mode == "deepseek":
        print(f"Agent 模式：deepseek（真实 API，模型：{settings.model or 'deepseek-flash'}）")
    else:
        print(f"Agent 模式：{mode}（离线模拟，不调用模型 API）")
    run_id = uuid4().hex
    task = Task(
        name=definition.name, goal=definition.goal,
        workspace=args.run_root.resolve() / run_id,
        input_files=tuple(definition.inputs), output_files=definition.outputs,
        validator=definition.validator, id=run_id,
    )
    prepare_workspace(definition, task.workspace)
    result = run_demo(task, agent=agent)
    print(f"任务状态：{task.status}")
    print(f"输出目录：{task.workspace}")
    print(f"总耗时：{result['elapsed']:.2f} 秒")
    if result["error"]:
        print(result["error"])
    return 0 if task.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
