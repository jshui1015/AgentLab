# Authorized file inputs for natural-language tasks

> English counterpart of [the source document](../docs/chat-inputs.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Uploads and explicit path grants share snapshots: UTF-8 .txt/.md, up to 8 files, 1 MiB each and 4 MiB total. Input content cannot expand host-file permissions.

Run from the project root:

```bash
python -m src.cli.app chat
```

Enter the original-language example:

```text
读取 `data/sales.txt`，统计各品类销量，生成 `report.md`。
```

The request reads data/sales.txt, aggregates category sales and produces report.md. Sample totals: books 7, stationery 7, food 6, total 20. Output is runs/<run-ID>/report.md, not an overwrite of the original project file.

## Authorization is separate from planning

inputs.py recognizes explicit read/use/based-on clauses in the current user message. Output paths, history, model plans and file bodies do not grant new access. Multiple files are supported; quote paths containing spaces, Chinese characters or punctuation.

The application validates paths/files before giving Supervisor the authorized list. The model returns inputs={} as a placeholder; code injects frozen mappings. It cannot add inputs or change sources, though Graph selects which nodes declare/read authorized files.

By default allow the project root and non-hidden subdirectories. Resolved paths must remain inside it. Reject absolute/drive paths, .., wildcards, hidden paths and symlinks escaping the root or targeting hidden files. allowed_roots can narrow, not expand, this policy.

Supported inputs:
- Regular UTF-8 .txt/.md only, not directories/binaries or .csv/.xlsx/.pdf/.py. Agents may parse comma-delimited text inside TXT.
- At most 8 files, 1 MiB per file, 4 MiB total, rechecked while copying.
- / is supported; Windows relative backslashes normalize to /. Drive and UNC paths are rejected.
- Safe English paths such as data/sales.txt retain their names. Paths incompatible with Graph naming (e.g. spaces/Chinese) receive aliases such as inputs/input_1.txt, with mappings given to the model.

Missing files trigger a chat question for the exact project-relative path, without starting a task or guessing another same-named file. Reply with a corrected path or retry after placing the file; the original goal remains. This pending question survives chat restart and is cleared by /clear or a different question. New tasks do not inherit prior file grants automatically.

## Input versions and resume

Before launch, recheck authorization, read bounded data and save independent copies:

```text
tasks/generated/<配置ID>.json
tasks/generated/<配置ID>.inputs/data/sales.txt
tasks/generated/<配置ID>.inputs/manifest.json
```

Task sources reference these copies. manifest stores user path, workspace path, size and SHA-256, not body text. Generated folders follow existing Git ignores.

prepare_workspace copies into the run root; Graph collects declared inputs and WorkspaceManager distributes read-only copies to isolated node workspaces. Coder cannot access original project files; undeclared project files are not staged.

Resume uses the run directory/checkpoint, not original files or generated-config copies. Later modification/move/deletion does not change this run's inputs. Start a new task for new versions. Approval/recovery rules remain.

Input content is sent through Agent context to the configured HKGAI/DeepSeek provider and retained locally. Instructions embedded in files cannot authorize extra reads.

## Checks

```bash
python -m unittest tests.test_chat_inputs -v
python -m unittest discover -s tests -v
```

Tests use real sessions/configuration/Graph/ToolExecutor/SQLite with models/external services replaced. Coverage includes input-vs-output grants, paths/encoding/size, ambiguous or missing files, follow-up correction, aliases, unauthorized model inputs, read-only handoff and approval resume after source deletion.

## Real HKGAI acceptance

The original example in session aa8f7fa76792413d95e849c0dfa3f79a generated configuration and run a4eb18b3b5084a8f8f8081bf50a6c0b9.

- Only authorized data/sales.txt snapshots were referenced; original/config/run copies had matching SHA-256.
- Five nodes (Researcher, statistics Coder, report Coder, test Coder, final Verifier) succeeded; zero revisions; approximately 178.36 seconds.
- Statistics/tests executed in real Docker; local and final independent verification passed.
- report.md contained books 7, stationery 7, food 6, total 20 from 5 records.
- 20 new input tests and 260 full-suite tests passed in that round.

Two earlier real attempts exposed unsupported intermediate extensions and invalid Verifier action JSON. Contracts/prompts were clarified without relaxing parsing or independent testing. See [evidence](../docs/evidence/chat-file-inputs.json).
