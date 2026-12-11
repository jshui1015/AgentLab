# Natural reply layer

The default ordinary CLI/Gradio delivery path and Gradio custom-team terminal receipts now use evidence-bound model paraphrasing. Progress and queued changes use the same composer through the shared conversation service. Low-level run/status/message export commands retain their machine-oriented formats.

## Runtime facts

The fact builder includes the user goal, active stage, pending planned work, succeeded-step count, outputs, declared feature scope, browser entry access evidence, failure classification, recovered defects, and snapshot-level file changes. Goal summaries use the opening sentence; the complete requirement remains in execution details and the underlying checkpoint. Assigned node goals are never promoted to itemized proof that every behavior was tested.

Functional changes can be explained using the requested feature scope plus recorded implementation and verification facts. They are explicitly distinguished from proven behavior. The system does not infer arbitrary functional correctness from changed filenames or a successful Graph.

## Generation and checks

The model proposes paragraphs with source fact IDs. Runtime validates the schema, complete source coverage, ID membership, size, and absence of model-supplied links/markup. A separate support audit checks assertions against the cited evidence. Rejected or failed responses fall back without changing task status. Runtime verdicts and verified entry links remain outside model control. Generation, audit verdict, sources, fallback reason and rendered text are saved under each run's `.presentation` directory. Results are cached to avoid repeated refresh calls.

This is a model-based semantic check, not a proof system. Conservative fallback remains necessary.

## Historical decisions

The semantic router distinguishes questions about recorded decisions from ordinary knowledge questions. The reply path retrieves source-linked requirements and proposal excerpts, selects relevant existing records, and records their message references in EXPLANATION_EVIDENCE events. Proposals remain labeled as proposals. Missing technical rationale is acknowledged rather than invented. Further suggestions are distinguished from historical explanations.

## Validation

82 regression checks: 81 passed, one skipped. Three real DeepSeek execution scenarios (software, document, data analysis) completed. Earlier presentation failures remain recorded. After fixing provider JSON prompting, historical-instruction handling and evidence-scope wording, all three final presentation outputs were model-generated and accepted by the support audit. The final presentation replay reuses immutable real execution evidence; it is not an additional set of Graph executions.

The real design-question test correctly explained that the recorded user required a standard-library module and independent tests, while no independent technical rationale was recorded. See `evidence/natural-reply-acceptance-20261208.json` for run IDs, source records, audit paths and the actual answer.

No fresh browser test was executed in this batch. Optional Gradio event-loop ResourceWarnings remain.
