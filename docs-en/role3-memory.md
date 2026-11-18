# Role-3 memory backend: stage 1

Based on upstream `ad83761`. This stage supplies persistent provider functions and tests against the existing GraphMemory adapter. Application lifecycle wiring and real-model comparisons are still pending. See the [local development scope](../ROLE3_DEVELOPMENT.md) and [full Chinese documentation](../docs/role3-memory.md).

All 21 memory tests and the full 470-test suite now pass, with no failures, errors or skips. Path canonicalization and outdated fixtures/assertions have been fixed without a temporary-directory override. See the [current evidence](../docs/evidence/role3-regression-fixed.json), [historical comparison](../docs/evidence/role3-regression-comparison.json) and [validation report](../docs/role3-validation.md). Work continues on `codex/role3-memory-v1`; main is not merged.

## Provider API

```python
from src.memory import retrieve_memory, record_experience

record_experience(actor_id, experience)  # stable string ID
retrieve_memory(actor_id, role, query, limit=3)  # list of scoped summaries
```

Use `AGENTLAB_MEMORY_PROVIDER=src.memory`. `AGENTLAB_MEMORY_DB` optionally selects a separate database for an experiment. Its default is `runs/memory/experiences.sqlite`; relative paths resolve against the repository root. The implementation uses only the Python standard library. Reads of a missing store do not create files.

Required experience fields: `task_id`, `subtask_id`, `attempt`, `role`, `outcome`, `summary`. Optional fields: `validation_scope` (defaults to `unverified`), `topics`, `feedback_summary`, `applicability`, and the legacy `idempotency_key`. Allowed outcomes are `SUCCEEDED/FAILED/CANCELLED/INVALIDATED`; scope is `final/local/local_or_failed/unverified`.

Queries filter by both runtime-supplied actor ID and role. Same-role agents remain separate. The database unique key is `(actor_id, task_id, subtask_id, attempt)`. Exact replay returns the original ID; a conflicting replay raises an error and leaves the original record unchanged. Caller-provided idempotency keys cannot override this rule.

Returned items contain `id/actor_id/summary/source_task_id` plus provenance, outcome, scope, relevance score and creation time. Outcome and validation scope are included in the summary because the existing adapter forwards a limited field set.

Retrieval uses English keywords and Chinese bigrams, with weights of 3 for tags, 2 for summary, and 1 for feedback/applicability. Unrelated records are excluded. `limit` accepts integers 0–20. This is a small-project lexical baseline, not semantic retrieval.

## Content and identity boundaries

The provider accepts only curated summary fields and rejects raw transcript/approval/credential fields. Recognizable credentials are redacted before storage, and remaining sensitive markers are rejected. Pattern matching cannot identify arbitrary private prose or unmarked secrets; callers must curate summaries first. Runtime-bound actor identity is required; this API is not user authentication. Keep the database outside agent tool workspaces and Docker mounts.

Summary, feedback and applicability limits are 1200, 400 and 200 characters. Tags accept up to 16 labels of at most 64 characters. Experience validity and feedback summarization will be connected to independent verification in the next stage.

## Offline acceptance

```bash
python3.13 -m unittest discover -s tests -p test_memory.py -v
python3.13 scripts/role3_memory_demo.py
```

Tests cover restart persistence, actor isolation, SQL parameters, replay/conflict handling, revisions, failure feedback, lexical retrieval, redaction, concurrent first writes, provider loading and adapter contracts. The synthetic demo uses temporary storage and makes zero model calls. Its [recorded evidence](../docs/evidence/role3-memory-backend.json) establishes backend/adapter compatibility, not whole-Graph operation or memory benefit.

Tests and the demo clean up temporary stores. Production stores persist until explicitly removed. For a fresh experiment, stop users of the store and select a new database path; do not delete the entire runs directory. Set a separate initial database snapshot for each comparison.

Setting the provider environment variable alone does not wire CLI/Gradio to memory. Mode propagation, per-actor context injection, terminal recording and checkpoint recovery are the next stage.
