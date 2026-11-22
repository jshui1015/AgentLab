# Docker environment diagnostics

Start Docker Desktop, wait for its Linux engine, then run docker info and docker image inspect python:3.13-slim --format '{{.Id}}' from the same terminal as AgentLab. Pull the base image only when it is missing.

Inspection distinguishes a missing CLI, unavailable engine, access denial, missing image, timeout, invalid immutable ID and other inspection failures. Errors retain bounded, credential-redacted Docker details and actionable instructions. An engine or permission failure while checking a cached dependency image must not trigger a build.

The original offline, read-only execution and immutable-image approval binding remain enforced. Task errors and root trace observations expose environment failure reasons. Resubmit terminal FAILED tasks after correcting the environment; resume does not rerun a completed failed run. Restart Gradio after updating. A successful engine/image health check is not an end-to-end booking-system acceptance test.
