"""Legacy dynamic graph CLI backed by the shared application interfaces."""
import argparse
from pathlib import Path

from src.application.runs import PROJECT_ROOT, resume_run, start_run
from src.cli.runs import result_exit_code


def main():
    parser = argparse.ArgumentParser(description="动态任务图调度（使用当前配置的模型提供商）")
    parser.add_argument("--task", type=Path, default=None)
    parser.add_argument("--resume", help="已有运行目录ID")
    parser.add_argument("--max-revisions", type=int, choices=range(4), default=None)
    args = parser.parse_args()
    if args.resume and (args.task or args.max_revisions is not None):
        parser.error("--resume不可同时指定任务或返工预算")
    try:
        if args.resume:
            print(f"恢复运行：{args.resume}", flush=True)
            result = resume_run(args.resume)
        else:
            result = start_run(args.task or PROJECT_ROOT / "tasks/word_count.json",
                max_revisions=1 if args.max_revisions is None else args.max_revisions)
    except (ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
    print(f"运行ID：{result['run_id']}；可使用 --resume {result['run_id']} 恢复")
    print(f"任务状态：{result['status']}；输出：{result['workspace']}")
    if result.get("error"):
        print(result["error"])
    return result_exit_code(result["status"])


if __name__ == "__main__":
    raise SystemExit(main())
