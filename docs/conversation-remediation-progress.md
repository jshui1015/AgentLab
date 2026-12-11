# Conversation remediation progress — 2026-12-08

## Verified changes

Chat display now uses an append-only timeline independently of paired model context. Each event has an ID, request ID, monotonic sequence, creation timestamp, role and kind. Completion appends after progress replies. Duplicate message replay does not append another response. Clear removes both records. Legacy records retain their original order because historical completion timestamps are unavailable.

UI strips storage metadata before passing messages to Gradio. Homepage feature entries suppress redundant homepage navigation; deep feature pages retain homepage navigation.

## Evidence

- Regression: 67 tests, 66 passed, 1 skipped. Gradio event-loop warnings remain.
- Real DeepSeek task: `fc77223693` is only a prefix; use the full run ID in `evidence/conversation-timeline-live-20261208.json`.
- Actual sequence: create request, progress question 1, reply 1, progress question 2, reply 2, final delivery. Reopened persisted history has this order. Graph SUCCEEDED.
- No generated application edits or run-status edits.

## Remaining work against the six-part plan

This is not completion of all six directions. Immediate acknowledgement events, full run/state-version binding and stale UI callback guards remain. Unified execution authorization and discussion-object tracking, stable delivery identity, historical-version navigation, richer grounded replies, and comprehensive interaction metrics still need implementation and acceptance. No fresh browser acceptance was performed for this patch. Legacy histories cannot be accurately reordered without trustworthy event timestamps.
