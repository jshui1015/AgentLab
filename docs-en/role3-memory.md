# Role-3 memory backend and runtime

Based on upstream `ad83761`. Persistent private memory is now connected to the shared application/Graph lifecycle and the existing Gradio app. See the [development scope](../docs/ROLE3_DEVELOPMENT.md), [Chinese API documentation](../docs/role3-memory.md), and [Memory Lab walkthrough](../docs/role3-memory-lab.md).

The full 497-test suite passes with no failures, errors or skips, including 21 backend tests, 12 runtime/lab tests, 3 test-profile/budget tests and 12 benchmark tests. The user subsequently authorized merging into main on 2026-11-18. All 497 tests passed again on `5f0906d` in 33.665 seconds before a conflict-free fast-forward integration. See [integration evidence](../docs/evidence/role3-main-integration.json) and the [raw log](../docs/evidence/role3-main-premerge-tests.log). Prior evidence remains unchanged, and `codex/role3-memory-v1` is retained for further work.

[memory-ab-v1](../benchmarks/memory_ab/v1/README.md) provides 24 public synthetic evaluation cases, 8 separate training fixtures, 8 curated lessons, host-only answer keys and a paired CSV/JSON runner. It covers word counts, explicit sentiment rules, sequence-sensitive deduplication and lexical retrieval. Default planning makes no API calls. A subsequent [real DeepSeek trial](../docs/evidence/memory-ab-real-20261118/README.md) completed 24 pairs/48 runs using 450 HTTP calls: published exact match was 9/24 off versus 11/24 on. Both additional on successes had correct but unpublished off drafts; one trial cannot establish causal or stable memory gains. Raw data, paired CSV and charts are retained separately from unit-test evidence.

Gradio now supports isolated on/off comparisons with a human-provided example, visible memory events, and saved-result replay without API calls. The latest real DeepSeek pair succeeded in both modes: off had no memory I/O, on retrieved one example and recorded four experiences. It used 16 model requests. Three earlier failed development attempts are retained separately. One small pair does not establish a quality or speed gain; formal HKGAI/Mid_Test evaluation remains pending.

Only explicit test entry points read local `NLP_TEST_*` credentials. Ordinary chat ignores that profile. Each test group shares a 12-request budget and a 2048-output-token cap per HTTP request, including retries. No real keys are committed.

## Provider API

```python
from src.memory import retrieve_memory, record_experience

record_experience(actor_id, experience)  # stable string ID
retrieve_memory(actor_id, role, query, limit=3)  # list of scoped summaries
```

Natural-language CLI and Gradio chat tasks enable memory by default when they launch a Graph. Ordinary questions use conversation context. Saved task JSON uses its declared `memory_mode`, with off as the default if omitted. Memory Lab and benchmark runs select on or off explicitly. The built-in provider defaults to `src.memory`; `AGENTLAB_MEMORY_PROVIDER` can select a trusted alternative. `AGENTLAB_MEMORY_DB` optionally selects a separate database for an experiment. Its default is `runs/memory/experiences.sqlite`; relative paths resolve against the repository root. Restore pins the original database and deduplicates writes. Off skips retrieval and recording. The provider uses only the Python standard library. Reads of a missing store do not create files.

Required experience fields: `task_id`, `subtask_id`, `attempt`, `role`, `outcome`, `summary`. Optional fields: `validation_scope` (defaults to `unverified`), `topics`, `feedback_summary`, `applicability`, and the legacy `idempotency_key`. Allowed outcomes are `SUCCEEDED/FAILED/CANCELLED/INVALIDATED`; scope is `final/local/local_or_failed/unverified`.

Queries filter by both runtime-supplied actor ID and role. Same-role agents remain separate. The database unique key is `(actor_id, task_id, subtask_id, attempt)`. Exact replay returns the original ID; a conflicting replay raises an error and leaves the original record unchanged. Caller-provided idempotency keys cannot override this rule.

Returned items contain `id/actor_id/summary/source_task_id` plus provenance, outcome, scope, relevance score and creation time. Outcome and validation scope are included in the summary because the existing adapter forwards a limited field set.

Retrieval uses English keywords and Chinese bigrams, with weights of 3 for tags, 2 for summary, and 1 for feedback/applicability. Unrelated records are excluded. `limit` accepts integers 0–20. This is a small-project lexical baseline, not semantic retrieval.

## Content and identity boundaries

The provider accepts only curated summary fields and rejects raw transcript/approval/credential fields. Recognizable credentials are redacted before storage, and remaining sensitive markers are rejected. Pattern matching cannot identify arbitrary private prose or unmarked secrets; callers must curate summaries first. Runtime-bound actor identity is required; this API is not user authentication. Keep the database outside agent tool workspaces and Docker mounts.

Summary, feedback and applicability limits are 1200, 400 and 200 characters. Tags accept up to 16 labels of at most 64 characters. Runtime summaries use conservative action templates plus curated independent-verification feedback; they do not rewrite agent policies or prove causal use of a memory.

## Offline acceptance

```bash
python3.13 -m unittest discover -s tests -p test_memory.py -v
python3.13 scripts/role3_memory_demo.py
```

Tests cover restart persistence, actor isolation, SQL parameters, replay/conflict handling, revisions, failure feedback, lexical retrieval, redaction, concurrent first writes, provider loading and adapter contracts. The synthetic demo uses temporary storage and makes zero model calls. Its [recorded evidence](../docs/evidence/role3-memory-backend.json) establishes backend/adapter compatibility, not whole-Graph operation or memory benefit.

Tests and the demo clean up temporary stores. Production stores persist until explicitly removed. For a fresh experiment, stop users of the store and select a new database path; do not delete the entire runs directory. Set a separate initial database snapshot for each comparison.

Setting the provider environment variable alone does not wire CLI/Gradio to memory. Mode propagation, per-actor context injection, terminal recording and checkpoint recovery are the next stage.
