# Generic task entry point (legacy)

> English counterpart of [the source document](../../docs/archive/generic-tasks.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

Task content is separate from the execution loop. Configurations live under tasks/; runtime loads them, copies inputs, runs the Agent and invokes a registered validator at finish.

## Examples

```powershell
python src/cli/main.py --agent deepseek --task tasks/word_count.json
python src/cli/main.py --agent deepseek --task tasks/line_count.json
python src/cli/main.py --agent deepseek --task tasks/normalize_spaces.json
python src/cli/main.py --agent deepseek --task tasks/beijing_time.json
```

Use mock/json-mock instead of deepseek during development to avoid API calls.

## Task configuration

```json
{
  "name": "line_count",
  "goal": "读取 input.txt，编写并执行 Python 脚本……",
  "inputs": {"input.txt": "fixtures/lines.txt"},
  "outputs": ["result.txt"],
  "validator": "line_count"
}
```

inputs keys are workspace names, values relative to the config file. Source/destination/output paths must be safe project-local paths; document inputs use .txt/.md. Each run has its own workspace.

The historical dedicated validators are word_count, line_count, normalize_spaces and beijing_time. Configuration cannot supply arbitrary validation code. Validators independently calculate expected results from current inputs/outputs. beijing_time checks format, UTC+08:00 and at most 120 seconds from validation time.

## Actions

- read_file: workspace text.
- write_file: create/update workspace text.
- run_python: existing Python script in restricted Docker.
- finish: request completion, then runtime verification.

The legacy task requires a successful Python execution in the current attempt. Backend still checks action format/paths.

## Adding tasks

Add JSON and TXT/MD inputs. For a new dedicated validator, implement/register it in evaluation/validators.py and allowlist its name in the loader. Mock needs a fixed script in agents/mock.py; real DeepSeek does not.

New dynamic tasks can use validator=agent and declared artifacts instead of a dedicated hard validator. See [general verification](../agent-verification.md) and current artifact limits in [architecture](../architecture.md).
