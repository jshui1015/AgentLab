# Execution observability

Monitoring does not control scheduling, permissions, approval, recovery or rework. Checkpoints and get_run_metrics remain authoritative.

## Inspect a run
Expand Execution details in Gradio for the timeline, agents, attempts, errors, tokens and DAG dependencies. It refreshes every three seconds while expanded and stops polling when collapsed. Restart Gradio to load the new panel.

~~~bash
python -m src.cli.app trace --run-id <RUN_ID>
python -m src.cli.app trace-export --run-id <RUN_ID>
~~~

## Configuration
Environment variables override the local .env:
~~~ini
AGENTLAB_OBSERVABILITY_ENABLED=true
AGENTLAB_TRACE_CONTENT=metadata
AGENTLAB_TRACE_EXPORTER=none
~~~

metadata stores redacted hashes and sizes, not input/output bodies. redacted additionally captures up to 16,384 characters. Automatic masking cannot classify all personal information; enable content capture only for authorized model contexts. Configured provider/search/Langfuse secrets, Bearer headers and common credentials are masked. Metadata-only capture does not export private conversation bodies. Monitoring files are not deliverables and stay under ignored runs/.

## Optional Langfuse
~~~bash
python -m pip install -r requirements-observability.txt
~~~
~~~ini
AGENTLAB_TRACE_EXPORTER=langfuse
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_PUBLIC_KEY=<your project public key>
LANGFUSE_SECRET_KEY=<your project secret key>
LANGFUSE_PROJECT_ID=<optional project ID for trace links>
~~~

The adapter uses native OpenTelemetry OTLP/protobuf with original IDs and timestamps. HTTPS is required except for loopback development. Docker execution remains offline. No LangChain or model-provider change is needed. See the [official OTLP protocol and attribute mapping](https://langfuse.com/integrations/native/opentelemetry).

At segment completion, a background worker attempts up to 100 pending records. Failed deliveries stay in the outbox. Retry with trace-export; repeat to drain additional batches. Only acknowledged requests are marked sent. Delivery is at least once: a crash after receipt may replay the same IDs. Strict cross-system exactly-once delivery is not claimed.

## Semantics
A run-derived trace ID spans planning, agents, calls, QA and resume segments. Separate tasks have separate traces; group conversation and previous-run IDs link continuations. Existing copied thread contexts isolate parallel node identities. Dependencies come from checkpoints, not the nesting tree.

Approval waits are separate from execution. Cached approvals retain execution IDs and are marked reused_result. Terminal resume does not add model/tool work, although existing run.resumed events may be retained. Open records at leased recovery become INTERRUPTED: their end time is an upper bound and duration_unknown is true.

Monitoring rows and outbox are atomic within their own DB, not across the execution checkpoint. Checkpoint events can fill timeline gaps, but unrecorded call completion may be lost at a crash. Monitoring never replays business actions. Storage/export faults leave business results unchanged.

API usage is per actual HTTP attempt; unavailable usage is explicit, not zero. Parent/child durations must not be summed as wall-clock time. No retroactive model details exist for old runs. Costs are not estimated. Chat intent extraction before Graph startup is outside this trace.

## Validation
Run python -m unittest tests.test_observability -q. With optional dependencies, a loopback receiver decodes actual OTLP protobuf and verifies IDs, timestamps, usage and retries. Without them, only the wire test is skipped. See [real DeepSeek evidence](../docs/evidence/observability-real.json).

No Langfuse Cloud credentials are configured, so cloud UI acceptance is not claimed. Gradio layout construction is not manual browser acceptance. Generated software passing test-client QA is not evidence of browser rendering correctness.

Failures are readable cards with node, agent, attempt, operation, file and reason. Technical details are collapsed. If checkpoint state says the node has subsequently succeeded, the card labels it as an earlier failure. Cards show the latest 50 failures; all records remain available in Calls and DAG dependencies.

Calls and DAG dependencies now shows a scrollable SVG dependency graph. Select a node to jump to its call group. Nodes show agent, state, attempts and observed execution duration; edges come from actual dependencies. Expand call rows for parameters/results; tokens, approval waits and reused results are labelled. Missing timing is N/A. Observed span durations do not replace official task metrics. Full JSON remains in Technical details.

Visualization and related monitoring checks: 32 tests passed; the Gradio app built with 115 components. Browser policy blocked the local-file preview, so browser click acceptance is not claimed.

Presentation refinements: internal __planning__ records belong to Task / planning rather than creating a phantom DAG node. An explicitly declared node with that name is preserved. Recovered by retry requires a later successful request matching parent, agent, attempt, model and input digest. Otherwise a completed task is only labelled as historical. Error cards show test/exception summaries and retain recorded output in a disclosure. Graph links remove underlines and keep hover/focus highlighting. 41 related checks and layout construction passed; no additional real API calls were needed.

The run overview uses a status badge and six responsive metric tiles: total time, active execution, human wait, model requests, completed nodes and rework rounds. Trace ID and export information are collapsed under Trace information. Disabled export is labelled local recording rather than showing a pending-export warning.
