# Internal defect handoff

Execution nodes can return `report_defect` for a defective declared input rather than asking the human which node should repair it.

```json
{"name":"report_defect","arguments":{"path":"app.py","command":"python test_rules.py","expected":"HTTP 400 for duplicate registration","actual":"HTTP 500 because the error page is missing"}}
```

The runtime records the reproduction, expected result, actual result and affected file. It accepts only declared input paths. The scheduler resolves the unique upstream producer from the graph, retains the consumer's existing output drafts, invalidates affected downstream results and reruns them within the saved revision budget. It does not widen write permissions or accept a model-selected owner. Ambiguous or unowned files cannot trigger automatic repair. Genuine requirement questions and sensitive tool approvals retain their existing human interaction paths.

Custom role IDs are supported through their runtime execution capabilities; no scenario names or application-specific file names are encoded in the routing policy. This is available to Graph file-producing execution nodes; ordinary standalone tool loops do not enable it by default.

## Validation on 2026-12-02

31 targeted tests passed across internal defect reports, application integration, rework, clarification, action parsing and scheduling:

```powershell
$env:PYTHONUTF8='1'
python -m unittest tests.test_internal_defects tests.test_graph_revision tests.test_graph_clarification tests.test_protocol tests.test_scheduler -q
```

Live DeepSeek recovery of run `a1dc54293db246d88d631273e5da09dc` successfully routed `impl-tests` reports to `impl-core`, reused the regression test draft and invalidated tests/docs/final QA. The model repaired normal page rendering. Docker regression then passed 10/13 checks; three error-page checks remained failing. The test node reported these defects internally, and the scheduler stopped at the saved revision limit of two. This is evidence of working handoff and honest bounded failure, **not** a successful end-to-end application delivery. Existing tool approvals encountered during recovery were reviewed separately.

An expanded check also exposed three failures outside this targeted set: Windows read-only `.git` marker mutation in `test_graph_hitl`, and the existing application-run publication/empty-output cases. They are not included in the 31 passing checks.

## Separate application repair

The missing `templates/error.html` was subsequently added to a separate delivery snapshot. The 13 original Docker regression checks and five independently written checks passed. The extra checks cover HTTP error responses, escaping and delivery of all literal render-template references. See `docs/evidence/internal-defect-application-repair.json`. This repair was performed by the coding assistant and verified deterministically; it is not a new successful Graph run and does not replace the original failed checkpoint.
