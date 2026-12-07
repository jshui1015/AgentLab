# Document handoff and follow-up repair (2026-12-04)

Documentation now receives related delivered test suites through acyclic producer dependencies. Pure document defects can be resolved by an independent re-review bound to changed document hashes, input hashes and the current attempt. Code defects and named test failures still require successful runtime evidence.

Known private draft hashes now cover owned source-code revisions as well as documents; this does not grant writes to inputs, external paths or bypass execution approval. Final delivery validation scans published roots only, rejecting actual missing dependencies while ignoring unused historical comparison code.

Live DeepSeek validation passed default-role booking Task 1, custom-team Task 1 and same-group dashboard Task 2. The dashboard inherited the previous artifacts automatically, passed final QA, and upgraded while retaining a synthetic booking created in the old live app. Old instance stopped; candidate is running. A real offline Chromium test executed 20 form/date/chart steps against the final package and passed without page errors.

Full regression: 633 tests, 621 passed and 12 platform skips. Subsequent package-boundary regression: 49 tests, 48 passed and one platform skip. Historical failed runs and early regression failures remain preserved.

This covers the listed software scenarios only, not the whole Mid_Test set or every UI/CLI continuation path. Restricted tests and private draft updates were reviewed and explicitly approved by the coding assistant; this is not a zero-intervention result. Third-party imports, environment access and server tests can still trigger execution review.

Evidence: docs/evidence/document-repair-summary.json, midtest-document-repair-real.json, midtest-custom-conversation.json, midtest-followup-browser.json, midtest-upgrade-business-probe.json and document-repair-regression-final.json. Full Chinese report: docs/document-repair.md.
