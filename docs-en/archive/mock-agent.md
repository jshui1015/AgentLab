# The first Mock Agent execution chain

> English counterpart of [the source document](../../docs/archive/mock-agent.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

This historical stage uses only the Python standard library and local Docker, without extra packages or model keys. It is a fixed word-count development example; MockAgent neither understands arbitrary goals nor calls an LLM.

## Run

Activate the existing Conda environment in the project directory:

```powershell
conda activate agentlab
python src/cli/main.py
python -m unittest discover -s tests -v
```

Each invocation creates runs/<task-ID>/ with generated word_count.py, container-produced result.md and run.json. Existing runs/smoke/ does not participate in verification.

## Reading order

1. orchestration/models.py: Task stores goal/workspace/state; Action name/arguments; ToolResult success/output/error/elapsed.
2. agents/mock.py: next_action returns write_file, run_python, finish in order. Agents propose, not execute.
3. tools/files.py: relative paths constrained to workspace, UTF-8.
4. sandbox/runner.py: Docker CLI with network/resource/time limits; timeout force-cleans this container's unique name and reports cleanup failure/name.
5. cli/main.py: run_demo requests/validates/executes actions and feeds results back; stop on failure, at most six rounds.

## Completion

finish requests completion only. Runtime compares this run's entire result.md with expected word counts. Missing/wrong report, tool failure or exhausted steps yields FAILED; only matching output yields SUCCEEDED. run.json records action order/output/errors/time/state, not a full event database, recovery or multi-agent collaboration in this historical entry.

## Tests and next replacement

test_smoke.py uses real Docker in temporary directories and checks report/three actions. test_runtime.py covers paths/UTF-8/invalid actions/error reporting/failure/limits. Mocked timeout cleanup does not prove real cleanup in every failure mode.

DeepSeek was connected through JsonAgent/DeepSeekClient ([guide](../deepseek.md)); historical course runs used [HKGAI](../hkgai.md). Keep the word-count acceptance while replacing inference, then separate fixed acceptance into task-selected validators for general goals. Current Graph capabilities are documented separately.
