# Unified conversation routing — 2026-12-06

Normal chat now distinguishes new work, continuation, lifecycle control, and unresolved clarification in one semantic decision. No dashboard/domain keyword rules select continuation. The runtime maps model-selected D-labels to verified deliveries in the same group conversation, validates the action schema, and rejects foreign targets. Exact short lifecycle commands retain a fast path.

Group routing clarifications persist the original request and structured question/answer history. Answering a target-selection question launches with that original goal, the actual answer, and the verified predecessor. Unrelated work supersedes the pending request. Plain assistant routing also preserves pending original requests for its normal planner; this change does not add new standalone-CLI artifact inheritance.

Regression: 80 tests run, 75 passed, 5 skipped. Includes domain-independent continuation, lifecycle ambiguity, pending original-goal preservation, scoped targets, and group dispatch. Command:

    python -m unittest tests.test_continuation_scope_repair tests.test_conversation_routing tests.test_application_messaging tests.test_assistant tests.test_semantic_app_controls tests.test_app_controls tests.test_runtime_reliability -q

Live configured-provider route probes (not full Graph/Docker execution):
- Dashboard request after stop: continue / none / D1.
- CSV analysis refinement: continue / none / D1.
- Target clarification answer initially asked again. Prompt corrected to resolve an unambiguous current delivery even when stopped. Repeat: continue / none / current / answers_pending=true.

Deployment status was stubbed in these probes; model classification used the configured API. Historical failed runs were not modified. Earlier dashboard run 3161c079161e445fbec6efc00707d111 failed with HTTP 402; this routing fix does not change that historical outcome. Restart Gradio to load updated source after active tasks finish.
