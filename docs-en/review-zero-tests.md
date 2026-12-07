# Routine test approvals and zero-test protection

The scoped offline test guard now supports local-module reload, context managers, temporary directory creation, Flask template-string rendering, application DB environment restoration and explicit Flask client cleanup. Runtime checks still restrict reload to immutable snapshot modules, DB writes to private /tmp, and environment mutations to approved application keys. HOST and PORT reads do not authorize writes.

Preflight rejects function-style test entries without a recognized runner, and unittest loading of a local pytest-only module. The guarded TextTestRunner also rejects an empty suite with ZERO_TESTS_COLLECTED. These protections cover recognized static patterns and standard unittest, not every custom framework or pytest plugin.

The original software dashboard test snapshot replay passed 18 delivered tests and 19 independent tests with zero approval requests. A fresh real DeepSeek Flash fixture-repair run passed two tests without approvals or business source changes. Evidence: docs/evidence/review-zero-real-snapshot-replay.json, review-zero-real-deepseek.json and review-zero-regression.json. This is not a complete new Mid_Test generation replay.
