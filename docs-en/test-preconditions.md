# Test preconditions and false rework prevention

Derived assertions must not blame application code before fixture operations are known to have succeeded.

The run_python preflight inspects the test entry and statically imported local tests. Recognized discarded HTTP mutations or subprocess.run outcomes produce REVISE_TEST with source locations and hashes. Agents must check status codes, returned identifiers, or process return codes before checking derived results; negative requests must explicitly assert their expected rejection.

Outstanding warnings block report_defect and successful completion. The same test entry must be repaired and rerun; a different passing test cannot clear it. Frozen snapshots are checked again, and existing permissions and Docker approvals remain in force. Genuine business failures can still follow the existing rework path.

## Validation

A live DeepSeek Flash run repaired the faulty test after two preflight findings, added success statuses, IDs and an expected 409 assertion, then passed in offline Docker without changing business source. Two explicit approvals were recorded (test overwrite and execution), so this is not evidence of fully unattended execution. Docker positive and negative controls also confirmed that a deliberately incorrect implementation still fails.

Evidence is stored under docs/evidence/test-preconditions-real-deepseek.json and test-preconditions-docker.json; the full regression report is test-preconditions-regression.json.

## Limits

This conservative guard recognizes common static patterns. It does not prove arbitrary Python data flow or cover every dynamic import, client library or control-flow pattern. Independent acceptance remains necessary. The current live experiment covers fixture repair, not a complete rerun of Mid_Test.
