import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application import runs
from src.application.human_requests import list_requests
from src.application import messaging
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.llm.actions import parse_action, ActionParseError
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import Action
from src.tools.git import GitTools, validate_remote_target

WORKER = Path(__file__).parent / "fixtures" / "graph_hitl_worker.py"
PROJECT = Path(__file__).resolve().parents[1]


class GraphHitlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.remote = self.root / "remote.git"
        subprocess.run(["git", "init", "--bare", str(self.remote)], check=True, capture_output=True)
        (self.root / "tasks").mkdir()
        (self.root / "tasks" / "push.json").write_text(json.dumps({"name": "push", "goal": "生成报告并提交推送",
            "inputs": {}, "outputs": ["report.md"], "validator": "agent"}), encoding="utf-8")
        patcher = patch.object(runs, "PROJECT_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, *args, code=0):
        process = subprocess.run(
            [sys.executable, str(WORKER), str(self.root), str(self.remote), *args],
            cwd=PROJECT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            timeout=30,
        )
        self.assertEqual(process.returncode, code, process.stdout + process.stderr)
        return process

    def start(self):
        process = self.call("run", "--task", "tasks/push.json")
        self.run_id = next((self.root / "runs").iterdir()).name
        self.workspace = self.root / "runs" / self.run_id
        commit_request = list_requests(self.run_id)[0]
        self.assertEqual(commit_request["action_name"], "git_commit")
        self.call("approve", "--run-id", self.run_id, "--request-id", commit_request["id"])
        self.call("resume", "--run-id", self.run_id)
        self.store = CheckpointStore(self.workspace / "checkpoint.sqlite")
        self.human = HumanApprovalService(ApprovalStore(self.workspace / "approval.sqlite"))
        self.assertIn("WAITING_APPROVAL", process.stdout)
        records = list_requests(self.run_id)
        self.assertEqual(len(records), 1)
        self.request = records[0]
        self.assertEqual(self.request["attempt"], 1)
        self.assertEqual(self.request["action"]["resolved_remote"], str(self.remote))
        self.assertEqual(self.store.load()["phase"], "safe")
        self.assertEqual(runs.get_run_status(self.run_id)["status"], "WAITING_APPROVAL")
        self.assertFalse((self.root / "push_calls.txt").exists())
        self.assertEqual(self.refs(self.remote), "")

    def refs(self, remote):
        result = subprocess.run(["git", f"--git-dir={remote}", "for-each-ref", "refs/heads"],
                                capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def approve(self, request_id=None):
        self.call("approve", "--run-id", self.run_id, "--request-id", request_id or self.request["id"])

    def execution_records(self):
        with self.human.store._connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM executions WHERE action_name='git_push'")]

    def test_process_exit_cli_approval_resume_pushes_exactly_once_and_continues(self):
        self.start()  # The first process has already exited successfully.
        continuation = self.store.load()["continuations"]["code"]
        self.assertTrue(Path(continuation["workspace"]).is_dir())
        self.assertEqual(continuation["pending"]["request_id"], self.request["id"])
        self.approve()
        self.assertEqual(self.execution_records(), [])  # Approval isn't execution.
        self.assertEqual(self.refs(self.remote), "")
        result = self.call("resume", "--run-id", self.run_id)
        self.assertIn("SUCCEEDED", result.stdout)
        self.assertTrue(self.refs(self.remote))
        self.assertEqual((self.workspace / "report.md").read_text(encoding="utf-8"), "hello")
        metrics = runs.get_run_metrics(self.run_id)
        self.assertEqual(metrics["execution_count"], 2)
        self.assertEqual(metrics["node_execution_counts"]["code"], 1)
        self.assertEqual(len(self.execution_records()), 1)
        self.call("resume", "--run-id", self.run_id)
        self.assertEqual((self.root / "push_calls.txt").read_text(encoding="utf-8").splitlines(), ["push"])
        self.assertEqual(len(self.execution_records()), 1)

    def test_unanswered_resume_keeps_request_attempt_history_and_workspace(self):
        self.start()
        before = self.store.load()["continuations"]["code"]
        self.call("resume", "--run-id", self.run_id)
        after = self.store.load()["continuations"]["code"]
        self.assertEqual(before, after)
        self.assertEqual(list_requests(self.run_id)[0]["id"], self.request["id"])
        self.assertEqual(runs.get_run_metrics(self.run_id)["execution_count"], 1)
        self.assertEqual(self.refs(self.remote), "")

    def test_rejection_is_returned_to_agent_and_never_pushes(self):
        self.start()
        self.call("reject", "--run-id", self.run_id, "--request-id", self.request["id"], "--reason", "keep local")
        self.call("resume", "--run-id", self.run_id)
        self.assertEqual(self.refs(self.remote), "")
        self.assertFalse((self.root / "push_calls.txt").exists())
        prompt = json.loads((self.root / "last_coder_prompt.json").read_text(encoding="utf-8"))
        observation = json.loads(prompt[-1]["content"])
        self.assertEqual(observation["last_result"]["error"], "keep local")
        report = json.loads((self.workspace / "graph.json").read_text(encoding="utf-8"))
        events = report["results"]["code"]["execution"]["events"]
        self.assertTrue(any(e["status"] == "REJECTED" for e in events))

    def test_changed_remote_requires_new_approval_before_push(self):
        self.start()
        self.approve()
        remote2 = self.root / "remote2.git"
        subprocess.run(["git", "init", "--bare", str(remote2)], check=True, capture_output=True)
        state = self.store.load()["continuations"]["code"]
        git = GitTools(Path(state["workspace"]), git_dir=Path(state["workspace"]).parent / "repository.git")
        self.assertTrue(git._run(["remote", "set-url", "origin", str(remote2)]).success)
        self.call("resume", "--run-id", self.run_id)
        new_request = list_requests(self.run_id)[0]
        self.assertNotEqual(new_request["id"], self.request["id"])
        self.assertEqual(new_request["action"]["resolved_remote"], str(remote2))
        self.assertEqual(self.refs(remote2), "")
        self.assertEqual(self.execution_records(), [])
        self.approve(new_request["id"])
        self.call("resume", "--run-id", self.run_id)
        self.assertTrue(self.refs(remote2))
        self.assertEqual(self.refs(self.remote), "")
        self.assertEqual((self.root / "push_calls.txt").read_text(encoding="utf-8").splitlines(), ["push"])

    def test_unknown_execution_stops_and_blocks_automatic_resume(self):
        self.start()
        self.approve()
        record = self.human.get_request(self.run_id, self.request["id"])
        execution, _ = self.human.begin_execution(ExecutionContext(self.run_id, "coder", "code", 1),
            Action(record["action_name"], record["action"]), request_id=record["id"])
        self.call("resume", "--run-id", self.run_id, code=1)
        status = runs.get_run_status(self.run_id)
        self.assertEqual(status["status"], "UNKNOWN")
        self.assertTrue(status["requires_review"])
        self.assertFalse(status["can_resume"])
        self.assertEqual(self.human.get_execution(execution["id"])["status"], "UNKNOWN")
        self.call("resume", "--run-id", self.run_id, code=2)
        self.assertEqual(self.refs(self.remote), "")
        self.assertFalse((self.root / "push_calls.txt").exists())

    def test_interruption_inside_approved_tool_is_not_a_safe_checkpoint(self):
        self.start()
        self.approve()
        (self.root / "interrupt_push").touch()
        self.call("resume", "--run-id", self.run_id, code=130)
        self.assertEqual(self.store.load()["phase"], "handler:code")
        self.call("resume", "--run-id", self.run_id, code=2)
        self.assertEqual((self.root / "push_calls.txt").read_text(encoding="utf-8").splitlines(), ["push"])
        self.assertEqual(self.refs(self.remote), "")

    def test_git_metadata_is_outside_work_mount_and_ignores_git_marker_tampering(self):
        self.start()
        state = self.store.load()["continuations"]["code"]
        work = Path(state["workspace"])
        metadata = work.parent / "repository.git"
        self.assertFalse(metadata.is_relative_to(work))
        self.assertTrue(metadata.is_dir())
        marker = work / ".git"
        if marker.is_dir():
            marker = marker / "config"
        if marker.exists():
            marker.chmod(0o600)
        try:
            marker.write_text("gitdir: /does/not/exist\n", encoding="utf-8")
        except PermissionError:
            self.skipTest("Host protects the .git marker; tamper variant requires writable marker support")
        self.approve()
        self.call("resume", "--run-id", self.run_id)
        self.assertTrue(self.refs(self.remote))

    def test_new_graph_human_conversations_and_paused_coder_private_delivery(self):
        self.start()
        conversations = messaging.list_conversations(self.run_id)
        self.assertEqual(len(conversations), 5)
        group = next(c for c in conversations if c["kind"] == "group")
        self.assertEqual(set(group["member_ids"]), {"human:user", "supervisor", "researcher", "coder", "verifier"})
        coder = next(c for c in conversations if c["kind"] == "direct" and "coder" in c["member_ids"])
        verifier = next(c for c in conversations if c["kind"] == "direct" and "verifier" in c["member_ids"])
        self.call("send", "--run-id", self.run_id, "--conversation", coder["id"], "--to", "coder", "--text", "PRIVATE-CODER-HINT")
        self.call("send", "--run-id", self.run_id, "--conversation", verifier["id"], "--to", "verifier", "--text", "PRIVATE-VERIFIER-HINT")
        self.call("resume", "--run-id", self.run_id)  # Still pending; no tool/model replay.
        self.approve()
        self.call("resume", "--run-id", self.run_id)
        prompt = (self.root / "last_coder_prompt.json").read_text(encoding="utf-8")
        self.assertIn("PRIVATE-CODER-HINT", prompt)
        self.assertNotIn("PRIVATE-VERIFIER-HINT", prompt)
        self.assertIn("SUCCEEDED", self.call("status", "--run-id", self.run_id).stdout)

    def test_human_private_message_reaches_agent_after_safe_negotiation_resume(self):
        (self.root / "interrupt_before_negotiation").touch()
        self.call("run", "--task", "tasks/push.json", code=130)
        self.run_id = next((self.root / "runs").iterdir()).name
        conversations = messaging.list_conversations(self.run_id)
        coder = next(c for c in conversations if c["kind"] == "direct" and "coder" in c["member_ids"])
        self.call("send", "--run-id", self.run_id, "--conversation", coder["id"], "--to", "coder", "--text", "BEFORE-NEGOTIATION")
        self.call("resume", "--run-id", self.run_id)
        prompt = (self.root / "last_negotiation_prompt.json").read_text(encoding="utf-8")
        self.assertIn("BEFORE-NEGOTIATION", prompt)
        self.assertEqual(runs.get_run_status(self.run_id)["status"], "WAITING_APPROVAL")

    def test_old_graph_restore_does_not_add_human_conversations(self):
        self.start()
        saved = self.store.load()
        state = saved["negotiation"]["router"]
        state["conversations"] = [c for c in state["conversations"] if c["kind"] == "group"]
        state["conversations"][0]["member_ids"].remove("human:user")
        self.store.save(saved)
        self.call("resume", "--run-id", self.run_id)
        state = self.store.load()["negotiation"]["router"]
        self.assertFalse(any("human:user" in c["member_ids"] for c in state["conversations"]))
        with self.assertRaisesRegex(ValueError, "旧运行不会自动迁移"):
            messaging.list_conversations(self.run_id)


class ExtendedActionTests(unittest.TestCase):
    def test_new_actions_validate_string_parameters_and_optional_fields(self):
        for name, arguments in (("update_file", {"path": "a.md", "content": "new"}),
                                ("delete_file", {"path": "a.md"}),
                                ("web_search", {"query": "test", "limit": "2"}),
                                ("fetch_url", {"url": "https://example.com", "max_chars": "1000"}),
                                ("git_commit", {"message": "report", "paths": '["a.md"]'}),
                                ("git_push", {"remote": "origin", "branch": "main"})):
            self.assertEqual(parse_action(json.dumps({"name": name, "arguments": arguments})).name, name)
        for arguments in ({"approval_id": "self-approved"}, {"branch": 123}, {"resolved_remote": "injected"}):
            with self.assertRaises(ActionParseError):
                parse_action(json.dumps({"name": "git_push", "arguments": arguments}))

    def test_git_remote_rejects_embedded_credentials_and_helpers(self):
        for target in ("https://token@example.com/repo.git", "ssh://user:secret@example.com/repo.git",
                       "ext::sh -c bad", "-upload-pack=bad"):
            with self.assertRaises(ValueError):
                validate_remote_target(target)
        for target in ("https://example.com/repo.git", "git@example.com:team/repo.git", "/tmp/local.git"):
            validate_remote_target(target)
