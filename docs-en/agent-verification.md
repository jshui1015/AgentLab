# General Agent verification

> English counterpart of [the source document](agent-verification.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Verifier is selected by the member's runtime role and reviews authorized inputs/deliverables. Group messages and model self-reports are not test evidence.

src.cli.graph uses an independent Verifier tool loop instead of mandatory task-specific hard validators, superseding the [archived role-1 handoff](archive/role1-handoff.md).

Coder finish checks declared artifacts exist, are readable and nonempty; it is not final acceptance. Verifier reviews the original goal, files and dependency evidence, writes tests and executes a read-only Docker snapshot. It may write/execute Python tests under verification_tests/, not modify original deliverables. Copies contain declared inputs/outputs only, so required runtime files must be declared.

Python outputs require actual independent testing with a latest successful run; modified tests must rerun. Documents may be reviewed directly. Valid rejection triggers bounded rework. Format errors can be repaired within 16 steps; exhaustion is execution failure, not fabricated verification failure. verification_events retains arguments, test source, real output/errors in node results. Review workspaces persist across processes; temporary execution copies are removed after use.

This does not prove exhaustive tests, correct complexity or absolute reliability; independent fixed evaluations remain necessary. Container code/inputs/artifacts are read-only; use /tmp for temporary writes. Coder/Verifier both follow [snapshot approval policy](python-execution-approval.md), with current risk/all distinctions.

New generic tasks use validator=agent; the original examples declare .py/.md/.txt, with current artifact support described in architecture.md. No algorithm-specific runtime validator is required. Legacy dedicated validators remain for single-Agent/fixed-team/historical integrations; their six-scenario report and newer heap run are different versions.

```powershell
conda activate agentlab
cd D:\hkust\NLP\agentlab
python -m unittest discover -s tests -v
python -m src.cli.graph --task tasks/python_heap.json --max-revisions 1
```

Heap requirements: MinHeap(iterable=()), push/pop/peek/len, duplicates/negatives/empty exceptions, delivered heap.py/test_heap.py/README.md. Real runs consume quota.

Historical subtask regression: 94 passed. Real HKGAI heap run bb28c0fc7fa447ed9ba0fc147dd81cab had 5 successful nodes; 3 Coders delivered implementation/tests/docs. Final Verifier passed 7 tests plus boundary checks, without rework.

## Booking dashboard behavior check

Set behavior_check=booking_dashboard on an agent-validator task declaring dashboard.py. After final verification and before publishing, an opt-in check requires local python:3.13-slim and node:26-slim images. dashboard.py accepts --records PATH and emits self-contained HTML to stdout.

Required course IDs: start-date, end-date, apply-filter, reset-filter, room-summary, cancellations, booking-bars, minute-bars, day-bars, hour-bars. An isolated DOM harness triggers Apply/Reset against synthetic booking data and checks room counts/durations, busiest days/hours and cancellation totals. The final node stores behavior_check; failure blocks publishing. Browser rendering/accessibility remain separate checks.
