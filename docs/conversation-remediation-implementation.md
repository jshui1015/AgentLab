# Conversation remediation implementation and acceptance

## Implemented

- Append-only chat display events with IDs, request references, sequence numbers and timestamps; model context remains paired. Completion is appended after progress messages. Run-start acknowledgements are persisted separately.
- Execution authorization is independent of target selection. Deferred requests cannot enter execution. Discussion focus and proposal versions are persistent. Discussion targets now survive the next authorization turn.
- Reply language is independent of artifact language. Progress uses recorded active goals when available; raw errors are nested in diagnostic details.
- Delivery identities and version chains persist in SQLite. Failed results are not promoted. Historical messages can display a newer-version notice. Historical document access is restricted to runs referenced by the current chat.
- Metrics report explicitly labeled sample sizes for understanding, execution, artifact validation, question repetition, requirement loss, wrong targets, duplicate starts, lost changes and status misreporting. Unmeasured fields remain unmeasured.

## Acceptance

Regression: 101 checks, 100 passed, one skipped. Existing Gradio event-loop warnings remain.

Real DeepSeek testing found two defects: discussion focus fell back to the latest document; then the execution boundary rejected older owned versions. Both were fixed. The original failed trials remain recorded. The final full two-document sequence selected the inventory parent, discussed before execution, updated stock warnings and retained the other delivery's version. A separate natural-language retry recovered the real pre-Graph ownership rejection.

Browser on port 7869: clicked handover.md in chat, inspected its preview and completed the download to the local Downloads folder. See the JSON report for run IDs and requirement checks. No generated business files or run states were manually changed.

## Remaining acceptance limits

This does not certify all six directions as universally complete. Legacy transcripts cannot be correctly reordered without original completion times. The new delivery index is not a migration of every historical application. No new failed-QA Graph recovery scenario or web upgrade rollback browser sequence was executed in this batch. Historical document navigation and version notices still need browser checks after restarting the latest UI. Natural response generation currently uses runtime-grounded structured templates, not a fully implemented constrained model presentation layer. Cross-request stale UI callbacks need a stronger revision protocol beyond the terminal-state guard.
