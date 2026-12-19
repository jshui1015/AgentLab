import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from src.application import chat, messaging, report_library, runs, scenarios, transcripts
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import Message
from src.storage.conversation_store import ConversationStore
from src.ui.report_center import standalone

LOCAL = "127.0.0.1"
ROLES = runs.PROJECT_ROOT / "FinalTest/09_reusable_cups_fact_check/01_role_initialization.md"


class ReportCenterTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for module in (chat, runs):
            self.enterContext(patch.object(module, "PROJECT_ROOT", self.root))

    def put(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def store(self, identity):
        return CheckpointStore(self.root / "runs" / identity / "checkpoint.sqlite")

    def test_reports_filter_by_collection_delivery_run_and_missing(self):
        self.put("FinalTest/02_second/02_task.md", "task")
        self.put("deliverables/FinalTest/01_first/report.html",
                 'Run ' + 'a' * 32 + ' · 2026-12-18 <h2>Delivery <span data-state="EXECUTION_SUCCEEDED">OK</span></h2>')
        self.put("docs/midtest-first.md", "# Results\n\n| A | B |\n|---|---|\n| 1 | 2 |")
        rows = report_library.catalog()
        self.assertEqual(len(rows), 3)
        self.assertEqual(report_library.search(rows, "FinalTest", "Execution only", "AAA"), [rows[0]])
        self.assertEqual(rows[0].date, "2026-12-18")
        self.assertEqual(rows[1].verdict, "Missing")
        self.assertEqual(report_library.search(rows, "All", "Reference", "FIRST"), [rows[2]])
        self.assertIn("<table>", standalone(rows[2]))
        self.assertFalse((self.root / "runs").exists())

    def test_report_never_embeds_untrusted_active_content_or_follows_symlinks(self):
        path = self.put("deliverables/FinalTest/01_one/report.html",
                        '<script>alert(1)</script><img src="https://example.org"><b onclick="x()">Text</b>')
        row, = report_library.catalog()
        html = standalone(row)
        self.assertIn("<b>Text</b>", html)
        for text in ("alert(1)", "https://example.org", "onclick"):
            self.assertNotIn(text, html)
        path.unlink()
        path.symlink_to(self.put("private.md", "secret"))
        with self.assertRaises(ValueError):
            standalone(row)
        self.assertEqual(report_library.catalog(), [])

    def test_only_completed_local_reports_are_listed(self):
        for identity, status in (("a"*32, "FAILED"), ("b"*32, "WAITING_APPROVAL")):
            self.store(identity).save(dict(task_id=identity, phase="safe", nodes=[], revisions=0,
                                          metadata={"task": {"name": "Sample"}}))
            graph = dict(status=status, task_id=identity, subtasks=[], revision_count=0, results={},
                         validation_summary=dict(delivery_status="FAILED", layers={}))
            self.put(f"runs/{identity}/graph.json", json.dumps(graph))
        self.put("runs/" + "c"*32 + "/checkpoint.sqlite", "invalid")
        row, = report_library.catalog()
        self.assertEqual((row.group, row.verdict, row.run_id), ("Local runs", "Failed", "a"*32))
        self.assertIn("Sample", standalone(row))

    def test_saved_chat_exports_all_turns_and_linked_versions_without_model(self):
        with patch.object(chat, "_client") as client:
            client.return_value.complete.side_effect = ["你好", "第二次"]
            session = chat.create_chat()
            session.reply("first sk-abcdefghij <script>bad()</script>")
            session.reply("again " + "f" * 32)
        state = ConversationStore(self.root / "runs/conversation-state.sqlite")
        state.save("chat:" + session.session_id, {"deliveries": [{"versions": ["a"*32, "b"*32]}]}, 0)
        for run in ("a"*32, "b"*32):
            self.store(run).save(dict(task_id=run, phase="safe", nodes=[], revisions=0, metadata={"task": {}}))
        with patch.object(chat, "_client", side_effect=AssertionError):
            data = transcripts.collect(client_host="::1", session_id=session.session_id)
        self.assertEqual(data["run_ids"], ["a"*32, "b"*32])
        self.assertEqual(len(data["messages"]), 4)
        self.assertEqual(data["warnings"], [])
        bundle = self.root / "out.zip"
        transcripts.export(bundle, data)
        with ZipFile(bundle) as result:
            self.assertEqual(set(result.namelist()), {"conversation.html", "conversation.json"})
            self.assertEqual(data, json.loads(result.read("conversation.json")))
            self.assertNotIn("sk-abcdefghij", json.dumps(data))
            html = result.read("conversation.html").decode()
            self.assertIn("第二次", html)
            self.assertIn("&lt;script&gt;", html)
            self.assertNotIn("<script>", html)

    def test_no_remote_export_or_arbitrary_paths(self):
        with self.assertRaisesRegex(ValueError, "hosting"):
            transcripts.collect(client_host="10.0.0.1", group_id="a"*32)
        for args in ({}, {"session_id": "../data"}, {"group_id": "../data"},
                     {"session_id": "a"*32, "group_id": "a"*32}):
            with self.assertRaises(ValueError):
                transcripts.collect(client_host=LOCAL, **args)

    def group(self):
        group, channel = scenarios.create_group(roles_file=ROLES)
        saved = runs.read_run_checkpoint(group)
        router = messaging._restore_router(saved)
        direct = next(c for c in router.conversations("human:user") if c.kind == "direct")
        router.send("human:user", Message(direct.id, "human:user", (direct.member_ids[1],), "private"))
        launches = saved["metadata"]["group_launches"] = {}
        for run in ("c"*32, "d"*32):
            message = router.send("human:user", Message(channel, "human:user", ("chief_editor",), "start", "task_request"))
            origin = dict(source_run_id=group, conversation_id=channel, message_id=message.id, child_run_id=run)
            launches[message.id] = {"origin": origin}
            child = messaging._restore_router(saved)
            def send(actor, recipient, content, kind):
                child.send(actor, Message(channel, actor, (recipient,), content, kind, run, "draft"))
            send("chief_editor", "reporter", '{"goal":"write","dependencies":{"secret":"private"}}', "delegate")
            send("reporter", "editor", "private", "text")
            send("reporter", "editor", "check?", "help")
            send("editor", "reporter", "yes", "result")
            send("reporter", "chief_editor", "ok", "accept")
            event = dict(actor_id="reporter", subtask_id="draft", action="request_help",
                         arguments=dict(recipient_id="editor", question="check?"))
            self.store(run).save(dict(task_id=run, phase="safe", revisions=0, metadata={"group_origin": origin},
                                      nodes=[dict(id="draft", assigned_agent_id="reporter", status="SUCCEEDED")],
                                      negotiation=dict(router=child.snapshot(), conversation_id=channel, events=[event]),
                                      results={"draft": {"local_verification": {"feedback": "looks good"}}}))
        saved["negotiation"]["router"] = router.snapshot()
        self.store(group).save(saved)
        return group

    def test_team_all_runs_approvals_and_task_exchanges_without_private_messages(self):
        group = self.group()
        request = dict(id="approve", kind="approval", question="Proceed?", status="APPROVED",
                       requesting_agent_id="reporter", created_at="2020-01-01", resolved_at="2020-01-02")
        with patch.object(transcripts.human_requests, "list_requests", return_value=[request]):
            data = transcripts.collect(client_host=LOCAL, group_id=group)
            filtered = transcripts.collect(client_host=LOCAL, group_id=group, include_work=False)
        self.assertEqual(len(data["run_ids"]), 2)
        self.assertEqual(data["warnings"], [])
        self.assertNotIn("private", json.dumps(data))
        kinds = [m["kind"] for m in data["messages"]]
        for kind in ("task_request", "approval", "APPROVED", "delegate", "help", "result", "accept", "local_verification"):
            self.assertEqual(kinds.count(kind), 2)
        self.assertEqual({m["kind"] for m in filtered["messages"]}, {"task_request", "approval", "APPROVED"})
        self.assertFalse((self.root / "runs/conversation-state.sqlite").exists())

    def test_legacy_run_without_agent_messages_warns_and_keeps_other_runs(self):
        group = self.group()
        store = self.store("d"*32)
        saved = store.load()
        del saved["negotiation"]
        store.save(saved)
        data = transcripts.collect(client_host=LOCAL, group_id=group)
        self.assertEqual(len(data["warnings"]), 1)
        self.assertEqual(sum(m["kind"] == "accept" for m in data["messages"]), 1)
        self.assertEqual(sum(m["kind"] == "task_request" for m in data["messages"]), 2)

    def test_mismatched_child_excluded_with_warning(self):
        group = self.group()
        store = self.store("d"*32)
        saved = store.load()
        saved["metadata"]["group_origin"]["source_run_id"] = "f"*32
        store.save(saved)
        data = transcripts.collect(client_host=LOCAL, group_id=group)
        self.assertEqual(data["run_ids"], ["c"*32])
        self.assertEqual(len(data["warnings"]), 1)
