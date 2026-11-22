# Local and final verification scope

The scheduler supplies verification_scope explicitly. Local QA checks the assigned subtask outputs, inputs and acceptance criteria. It must not reject correct intermediate notes because a downstream report is not produced yet. Original user constraints remain authoritative for the applicable facts and behavior; incorrect local arithmetic must still fail. Final QA checks the whole request, clarifications and all final deliverables.

The scope is runtime-controlled, not supplied by model or file contents. Approval continuations preserve and validate it; resumed histories receive the same scope rule. Rejected verdicts are not changed automatically and rework budgets are unchanged.

Real DeepSeek rerun 03539b0540df4d60a9db1907d11aba87 passed analysis, report writing and final QA with the original request and input. The verified total is 350 kWh. See [evidence](../docs/evidence/verification-scope-real.json). The old failed run remains unchanged.
