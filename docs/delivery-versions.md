# Versioned application and document delivery

The shared delivery resolver separates logical delivery ID, first verified version, current source version, current usable instance and deployment history. Workspace cards, historical-version annotations and application controls now use the shared resolution. Open/stop/status/restart target the usable instance rather than a failed candidate. Source artifacts remain immutable.

Single-page names use the earliest recorded browser heading. Single-page homepage links are deduplicated. Historical messages retain their persisted original text; their display removes obsolete clickable app links, adds an idempotent historical-version annotation, and offers the current usable link. Document artifact links remain bound to their original run. Passive history reads do not inspect Docker; the active application card uses the existing bounded status cache to inspect candidate availability.

## Rollback correctness

Real fault injection found that an old stopped container could yield a ROLLED_BACK journal without a usable URL. Rollback now restores a previously browser-verified predecessor, checks ownership and loopback binding, starts/unpauses it as needed, and verifies its health before publishing RUNNING. Redirects are rejected. If no predecessor URL can be recovered, the result is PREVIOUS_VERSION_UNAVAILABLE, not a false rollback success.

After this fix, a retry through deployments.start with candidate entry-acceptance failure automatically produced FAILED for the candidate, ROLLED_BACK for the upgrade and RUNNING for the predecessor. The newest source remains distinct from the usable instance.

## Acceptance

- Regression: 89 checks, 84 passed, five skipped.
- Separate real Docker lifecycle test passed: data copy, upgrade activation, restart persistence and rollback.
- Real DeepSeek creation and upgrade, then candidate fault injection and post-fix automatic rollback used three immutable source runs.
- Browser inspection confirmed Workshop Agenda, Registration and Closing, and the second-version step-free footer at http://127.0.0.1:44833/. The rejected third-version footer was absent. UI on port 7871 showed historical entries, the available-version link and the distinction between newer source and usable instance.

See evidence/delivery-version-acceptance-20261209.json and evidence/delivery-automatic-rollback-20261209.json for IDs, statuses and scope.

## Remaining limits

This was recovery-assisted acceptance, not an uninterrupted autonomous conversational pass. Tests required reviewed approvals. A natural-language resume was misclassified as a queued change; its evidence is retained and this interaction defect remains open. Legacy catalog migration and a stable URL alias are not included. User-facing links are resolved to the current usable instance, but physical ports may change. Existing Gradio event-loop warnings remain. No Git commit or push was performed.
