"""Run with python -m src.cli.team --agent hkgai."""
import argparse
from pathlib import Path
from uuid import uuid4

from src.cli.main import PROJECT_ROOT, create_agent
from src.config import load_settings
from src.llm.scripted import ScriptedClient, task_client
from src.orchestration.collaboration import Collaboration
from src.orchestration.models import Task
from src.orchestration.tasks import load_task_definition, prepare_workspace


def main():
    parser = argparse.ArgumentParser(description="Supervisor/Coder/Verifier协作入口")
    parser.add_argument("--agent", choices=("json-mock", "hkgai"), default="json-mock")
    parser.add_argument("--task", type=Path, default=PROJECT_ROOT / "tasks/word_count.json")
    args = parser.parse_args()
    try:
        definition = load_task_definition(args.task, PROJECT_ROOT)
        if args.agent == "hkgai":
            settings = load_settings(PROJECT_ROOT)
            clients = [create_agent("hkgai", settings).client for _ in range(3)]
        else:
            clients = [ScriptedClient(['{"coder_goal":"按原要求编写并执行脚本","verifier_goal":"检查最终产物"}']),
                task_client(definition.name, "input.txt" if definition.inputs else ""),
                ScriptedClient(['{"passed":true,"feedback":"离线验收响应；硬规则仍实际执行"}'])]
    except ValueError as exc:
        parser.error(str(exc))
    task = Task(definition.goal, PROJECT_ROOT / "runs" / uuid4().hex,
                name=definition.name, input_files=tuple(definition.inputs),
                output_files=definition.outputs, validator=definition.validator,
                original_user_request=definition.original_user_request,
                clarifications=definition.clarifications,
                requirement_tracking=definition.requirement_tracking)
    prepare_workspace(definition, task.workspace)
    result = Collaboration(*clients).run(task)
    print(f"协作模式：{args.agent}；任务状态：{result['status']}；耗时：{result['elapsed']:.2f}秒")
    print(f"输出目录：{task.workspace}")
    if result["error"]:
        print(result["error"])
    return 0 if result["status"] == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
