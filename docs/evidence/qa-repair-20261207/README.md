# QA test repair — 2026-12-07

Implemented a bounded verifier-local path (two accepted repairs). Repairs retain before/after source, failed execution and separate model evidence review; structural checks reject removal of cases/assertions and skip/xfail markers. An accepted write invalidates earlier test success. Pending repair cannot finish without execution. Repair state is carried by existing persisted verifier events/continuation, not a development revision counter. A negative verdict without producer defects after a failed test is classified as testing_error and does not request upstream rework. Structured producer defects still use existing scheduler routing. UI supports classified and recovered error metadata.

Validation: 44 tests run, 43 passed, 1 skipped (QA repair guards, verifier, graph revisions and error cards).

Real configured DeepSeek + offline Docker controlled probe: seeded a wrong whole-page assertion in verification_tests/test_inventory.py. Model independently reviewed the scope correction, preserved the failed case/assertion, restricted it to table markup, added a separate confirmation check, executed two tests successfully and finished. result.json retains the failed execution, changed source, review and recovered execution. This is a verifier-level controlled experiment, not a natural-language full Graph run; the initial wrong assertion was seeded by the harness.

Remaining limitations: semantic preservation is model-reviewed, not a proof; current structural counters do not prove semantic equivalence. Full natural-language Graph replay, exhaustive pause/resume fault injection and correlating original tool spans with recovered QA events in the trace viewer remain unverified. Existing failure records were not changed.
