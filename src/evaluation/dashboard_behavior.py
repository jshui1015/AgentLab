"""Deterministic acceptance for the offline booking dashboard deliverable."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


def check_dashboard(source):
    """Generate HTML and exercise its date controls in isolated containers."""
    fixture = {
        "rooms": ["alpha", "beta", "gamma"],
        "bookings": [
            {"room": "alpha", "start": "2026-11-16T09:00", "end": "2026-11-16T10:00"},
            {"room": "alpha", "start": "2026-11-16T10:00", "end": "2026-11-16T11:30"},
            {"room": "beta", "start": "2026-11-17T13:00", "end": "2026-11-17T15:00"},
        ],
        "cancellations": [{"room": "beta", "start": "2026-11-17T15:00", "end": "2026-11-17T16:00"}],
    }
    command = ["docker", "run", "--rm", "--pull", "never", "--network", "none",
               "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "--cpus", "1", "--memory", "256m", "--pids-limit", "64"]
    if os.name == "posix":
        command += ["--user", f"{os.getuid()}:{os.getgid()}"]

    try:
        with tempfile.TemporaryDirectory(prefix="agentlab-dashboard-") as folder:
            root = Path(folder)
            (root / "dashboard.py").write_text(source, encoding="utf-8")
            (root / "records.txt").write_text(json.dumps(fixture), encoding="utf-8")
            generated = subprocess.run(
                [*command, "--mount", f"type=bind,source={root},target=/check,readonly",
                 "-w", "/check", "python:3.13-slim", "python", "-B", "-X", "utf8",
                 "dashboard.py", "--records", "records.txt"],
                capture_output=True, timeout=20,
            )
        if generated.returncode:
            return {"success": False, "feedback": "Dashboard generation failed: " +
                    generated.stderr.decode("utf-8", errors="replace")[-1200:],
                    "infrastructure_error": generated.returncode in (125, 126, 127)}
        if len(generated.stdout) > 1_000_000:
            return {"success": False, "feedback": "Dashboard HTML exceeds the 1 MB acceptance limit"}
        harness = Path(__file__).with_name("dashboard_dom_check.js").read_text(encoding="utf-8")
        checked = subprocess.run(
            [*command, "-i", "node:26-slim", "node", "-e", harness],
            input=generated.stdout, capture_output=True, timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"success": False, "feedback": f"Dashboard behavior check could not run: {exc}",
                "infrastructure_error": True}
    message = checked.stdout if checked.returncode == 0 else checked.stderr
    return {"success": checked.returncode == 0,
            "infrastructure_error": checked.returncode in (125, 126, 127),
            "feedback": message.decode("utf-8", errors="replace").strip()[:1800]}
