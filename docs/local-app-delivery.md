# Local application delivery

Verified successful Graph runs automatically attempt local delivery. Supported applications include Flask scripts exporting `app`, Python standard-library `HTTPServer` / `ThreadingHTTPServer` applications, and standalone `index.html`. Python entries are detected from published root-level scripts, prioritizing app.py, main.py and server.py; test/check runners are excluded. Reports and algorithm modules do not start a service. Arbitrary frameworks, Flask app factories and public hosting are not supported.

Users do not need to click Run or Start after verification. The task's chat reply displays a clickable Open app URL, or startup progress/failure details. The five-second delivery poll refreshes that task's delivery footer without appending duplicate messages or replacing unrelated turns. The Workspace repeats the status/link as secondary information. Deployment control buttons have been removed.

Use direct commands such as `stop this app`, `restart the website`, `open the app`, `停止这个应用`, or `重启刚才的网站`. These are handled by a conversation-scoped local control router before task planning, in both default chat and custom-team chat. Commands target the current conversation's latest task delivery; unsupported or ambiguous wording stays on the normal conversation path. Group messages and replies are persisted, and a duplicate group message ID does not repeat its action. Opening returns a URL; it does not launch an external browser. A restart preserves the Docker data volume but may allocate a new host port; the returned URL is refreshed.

Viewing an older successful delivery also triggers background startup when not previously deployed, or when an old adapter recorded NOT_APPLICABLE. Failed startups and manually stopped apps are not automatically retried repeatedly. CLI task summaries include the ready URL. Restart Gradio after updating code.

Docker must be running. Deployment reuses the immutable Python image recorded by verification, or `AGENTLAB_DEPLOY_IMAGE` if explicitly configured. Flask must already exist in this image. Missing images/dependencies are reported as deployment failures; deployment does not run pip on the host or download dependencies automatically. `AGENTLAB_AUTO_DEPLOY=0` disables automatic startup.

Each deployment freezes published files and binds them read-only. Application files and databases live in a dedicated Docker volume, separate from published outputs. Containers use memory, CPU and PID limits, a read-only root, dropped capabilities and no-new-privileges. No host Docker socket is mounted. HTTP is exposed only on a dynamically allocated 127.0.0.1 port. Unlike test containers, app containers use Docker's normal bridge networking; outbound network isolation has not been implemented. Links are usable on the server computer, not on another user's remote computer.

The HTTPServer adapter runs the declared script as __main__ inside Docker, binding standard-library HTTP servers to container port 8080 on 0.0.0.0 even when the original script hard-codes localhost or another port. The host port remains loopback-only. The deployment identity includes file hashes, image identity, entry script and adapter version. Repeated startup reuses the same named instance. Stop preserves the container and data volume; Start resumes it. Data volumes are deliberately not deleted automatically. Follow-up Graph runs get separate instances; migration and atomic replacement of an older running app are not implemented.

Startup checks HTTP responsiveness, not full business correctness or browser usability. Redirect-only entry routes are not yet supported by the health check. Code acceptance and deployment state are separate: failure to start never makes an app ready, nor overwrites Graph acceptance. State and startup error details are stored under the run's `.deployment/state.json`.

## Validation

On 2026-12-02, 22 deployment/UI checks passed; the combined run with the seven internal-defect tests passed 29 checks. Gradio built successfully. Run with PYTHONUTF8=1; the test shell used GIT_CONFIG_COUNT=0 to avoid an incomplete injected credential configuration affecting temporary Git repositories.

A real previously verified standard-library HTTP app (`934b6313e4394ffc82eb647549747d0c`) was started using automatic() with no UI start action. It reached RUNNING, returned HTTP 200, displayed its workshop table in the browser, and repeated start reused its container. This validates delivery of an existing successful run; no new LLM task generation was needed. Prior Flask/static checks remain supported.

Application acceptance and deployment are separate. A failed Graph (including a historical run whose rework budget was exhausted) is never made deployable by this adapter.
