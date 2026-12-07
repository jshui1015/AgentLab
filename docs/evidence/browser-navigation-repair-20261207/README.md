# Browser fixture navigation repair

Failed run: `b213a784b8294b59a83dcafc080ee64c` (historical state unchanged).

The browser test started on /dashboard and tried to fill the booking form. Its automatic repair was blocked because only the user-facing dashboard feature was declared. This confused feature delivery with fixture setup navigation.

Changes:
- Derive concrete same-origin navigation paths from delivered route decorators and template hrefs. Reject external URLs, traversal, and route templates.
- Repair may select a source-backed initial page and insert real local anchor clicks between existing steps.
- Every original action, fixture value, numeric expectation, calculation and assertion must remain in order. Changing the framework, deleting fixtures, external navigation or weakening values remains rejected.
- An unresolved fixture selector/navigation error remains an unverified QA contract; it is not automatically treated as an implementation defect when all declared feature checks passed.

Validation:
- Six repair guard tests passed; related regression: 42 cases, 34 passed, 8 opt-in Docker cases skipped.
- Real DeepSeek repaired the ORIGINAL failed contract against the ORIGINAL unmodified final package.
- Real offline Docker browser execution: 39/39 steps passed; dashboard feature passed; no page errors.
- Includes four actual fixture submissions, date-filter numeric assertions and chart-change assertion.
- See original-contract.json, repaired-contract.json and browser-result.json for evidence. This is a focused replay of the failed acceptance stage, not a new full Graph run; the original run was not manually marked succeeded.

Existing Gradio workers must restart to load these Python changes. No automatic process restart was performed because it could interrupt an active user task.
