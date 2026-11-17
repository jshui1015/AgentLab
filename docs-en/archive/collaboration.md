# Minimal three-Agent collaboration (legacy)

> English counterpart of [the source document](../../docs/archive/collaboration.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

From the repository root, with Docker:

```powershell
python -m src.cli.team --agent json-mock --task tasks/beijing_time.json
python -m src.cli.team --agent hkgai --task tasks/beijing_time.json
```

json-mock checks data flow offline. hkgai uses local .env and separate Supervisor/Coder/Verifier clients/contexts. Supervisor generates two stage goals; Coder reuses the restricted tool loop; Verifier independently reviews declared outputs. Model approval cannot override hard-rule failure. Goals retain original requirements.

Models receive only identity-visible messages; runtime fixes sender identity. collaboration.json records subtasks/dependencies/status/time/verification and Supervisor-visible messages. Coder's run.json is not the overall collaboration state.

This is a fixed-role serial chain, not an arbitrary graph. Default two attempts, six actions each including failures. Tool/hard-validator failures return to Coder for repair. Verifier rejection is forwarded by Supervisor; Coder retains history and reruns before independent review. Each attempt needs its own successful Python record; old success cannot finish a new attempt.

collaboration.json.attempts preserves evidence; subtasks include attempt_count/max_attempts. Exhaustion yields FAILED. Protocol/API errors stop without automatic network retries. Original single-Agent mode still stops on tool failure by default.

At this historical stage arbitrary model messaging/delegation, concurrency, HITL, durable recovery and per-Agent private sandboxes were absent. Handoff read current workspace through runtime and each run used a fresh Collaboration. These are legacy-entry limits, not current Graph limits.
