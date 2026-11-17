from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import uuid4


PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Preserve the existing direct script entry point.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_settings
from src.orchestration.models import Task
from src.orchestration.tasks import load_task_definition, prepare_workspace
# Keep existing imports working for the legacy entry point and its callers.
from src.orchestration.runtime import create_agent, execute_action, run_demo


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
        original_user_request=definition.original_user_request,
        clarifications=definition.clarifications,
        requirement_tracking=definition.requirement_tracking,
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
