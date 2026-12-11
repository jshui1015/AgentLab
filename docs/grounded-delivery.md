# Grounded replies and versioned delivery

`conversation_facts.py` builds immutable presentation facts with source references. It reports completed files, browser entry access checks, runtime failure categories, recovered defects, and verified snapshot changes. Snapshot equality can justify unchanged files, but cannot establish preservation of sections inside a modified file. Missing evidence produces no preservation claim.

The optional organizer receives known fact IDs and can select only their order. It cannot supply user-visible claims or links. Invalid output or model failures fall back to deterministic rendering. This conservative default avoids making a second model call a prerequisite for delivery.

`delivery_view.py` resolves the stable delivery index to the latest recorded running version with successful browser entry checks, without Docker inspection. Canonical single-page names use the first available recorded browser heading. Failed continuation presentation resolves its verified parent so that a still-usable previous app remains accessible. The existing delivery index stores the logical identity and version history; document links remain bound to run and filename.

Replies and artifacts use separate language choices. Current CLI chat language is passed explicitly; artifact output_language does not determine the reply language. Execution details contain run status, elapsed figures when available, deployment status and fact sources. Raw errors are nested under Diagnostics.

Validation: 73 regression checks, 72 passed and one skipped. A real DeepSeek discussion/revision/document execution completed; see `evidence/grounded-delivery-summary-20261208.json` for its run ID. This batch did not repeat the full real-browser web upgrade/rollback scenario. Existing event-loop warnings remain. Legacy transcripts remain historical records rather than being rewritten as new runtime facts.
