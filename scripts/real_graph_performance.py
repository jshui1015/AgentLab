"""Record real HKGAI/Docker call counts without changing agent recovery behavior."""
import argparse
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.application.provenance import capture_provenance
from src.application.runs import start_run, resume_run, get_run_metrics
from src.llm.hkgai import HKGAIClient
from src.sandbox.runner import DockerRunner


def main():
    parser = argparse.ArgumentParser(description='真实 HKGAI 与 Docker 的 Graph 调用计数（消耗模型额度）')
    parser.add_argument('--task', type=Path, default=Path('tasks/fibonacci.json'))
    parser.add_argument('--resume')
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    task_path = args.task if args.task.is_absolute() else ROOT / args.task
    directory = ROOT / 'docs/evidence/short-algorithm-runs'
    prior_path = directory / (args.resume + '.json') if args.resume else None
    prior = json.loads(prior_path.read_text()) if prior_path and prior_path.exists() else {}
    calls, containers = list(prior.get('model_calls', [])), list(prior.get('docker_calls', []))
    provenance = capture_provenance(ROOT, task_path)
    original_complete, original_run = HKGAIClient._complete, DockerRunner.run_snapshot

    def complete(client, messages, *positional, **keywords):
        system = messages[0]['content'] if messages else ''
        role = ('verifier' if 'Verifier' in system else 'supervisor' if 'subtasks' in system
                else 'negotiation' if '被分配任务的Agent' in system else 'coder')
        row = {'role': role, 'input_characters': sum(len(m['content']) for m in messages)}
        calls.append(row)
        started = time.monotonic()
        try:
            response = original_complete(client, messages, *positional, **keywords)
            # Observation must never preempt the agent's own JSON repair path.
            try:
                action = json.loads(response)
                row.update(action=action.get('name'), path=action.get('arguments', {}).get('path'))
            except (ValueError, TypeError, AttributeError):
                row['action'] = 'unparsed_response'
            return response
        except Exception as exc:
            row['error_type'] = type(exc).__name__
            raise
        finally:
            row['elapsed_seconds'] = time.monotonic() - started

    def run(runner, workspace, entry, *positional, **keywords):
        row = {'entry': entry}
        containers.append(row)
        result = original_run(runner, workspace, entry, *positional, **keywords)
        row.update(success=result.success, output=result.output, error=result.error)
        return result

    with patch.object(HKGAIClient, '_complete', complete), patch.object(DockerRunner, 'run_snapshot', run):
        result = resume_run(args.resume) if args.resume else start_run(args.task, max_workers=args.workers)
    evidence = {'run_id': result['run_id'], 'status': result['status'],
        'real_hkgai': True, 'real_docker': True, 'planning_mode': result.get('planning_mode'),
        'model_call_count': len(calls), 'docker_call_count': len(containers),
        'model_calls': calls, 'docker_calls': containers, 'metrics': get_run_metrics(result['run_id']),
        'provenance': prior.get('provenance', provenance)}
    if args.resume:
        evidence['resume_provenance'] = provenance
    directory.mkdir(exist_ok=True)
    destination = directory / (result['run_id'] + '.json')
    destination.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: evidence[k] for k in ('run_id', 'status', 'planning_mode', 'model_call_count', 'docker_call_count')}, ensure_ascii=False))
    print('证据：' + str(destination))
    return 0 if result['status'] in {'SUCCEEDED', 'WAITING_APPROVAL', 'WAITING_HUMAN'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
