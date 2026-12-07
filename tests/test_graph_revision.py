import json
import unittest
from collections import Counter
from src.orchestration.models import AgentProfile, Conversation
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.orchestration.negotiation import Negotiator
from src.orchestration.scheduler import GraphScheduler
from src.llm.scripted import ScriptedClient


def row(identity, role, dependencies=()):
    return {"id": identity, "goal": identity, "capability": role,
            "dependencies": list(dependencies), "acceptance_criteria": ["done"]}


class GraphRevisionTests(unittest.TestCase):
    def setup_graph(self):
        registry = AgentRegistry()
        for role in ("coder", "researcher", "verifier", "supervisor"):
            registry.register(AgentProfile(role, role, (role,), ("delegate_task",)))
        return registry

    def test_rework_invalidates_downstream_and_keeps_independent_results(self):
        registry = self.setup_graph()
        calls, feedbacks = Counter(), []
        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == "code":
                if calls[node.id] == 2:
                    feedbacks.append(inputs["__revision__"]["feedback"])
                    self.assertEqual(inputs["__revision_files__"], {"report.txt": "saved output"})
                return {"success": True, "version": calls[node.id], "artifacts": {"report.txt": "saved output"}}
            if node.id == "derived":
                return {"success": True, "version": inputs["code"]["version"]}
            if node.id == "review":
                self.assertEqual(inputs["derived"]["version"], calls[node.id])
                return {"success": calls[node.id] == 2, "revision_required": calls[node.id] == 1,
                        "feedback": "修正内容"}
            return {"success": True}
        plan = json.dumps({"subtasks": [row("prep", "researcher"), row("code", "coder", ("prep",)),
            row("derived", "researcher", ("code",)), row("independent", "researcher"),
            row("review", "verifier", ("derived",))]})
        result = GraphScheduler(registry, {r: handler for r in ("coder", "researcher", "verifier")}).run(plan, "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(calls, {"prep": 1, "code": 2, "derived": 2, "independent": 1, "review": 2})
        self.assertEqual(feedbacks, ["修正内容"])
        self.assertEqual({x["subtask_id"] for x in result["invalidated_results"]}, {"code", "derived", "review"})
        rejected_code = next(row for row in result["invalidated_results"] if row["subtask_id"] == "code")
        self.assertEqual(rejected_code["revision_feedback"], "修正内容")
        self.assertEqual(result["results"]["code"]["version"], 2)

    def test_document_rework_then_final_cli_defect_routes_to_code_owner(self):
        calls = Counter()
        defects = [{"command": "app cancel --id A", "expected": "exit 0",
                    "actual": "unknown argument", "files": ["app.py"]}]

        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == "docs" and calls[node.id] == 1:
                return {"success": False, "local_verification": {
                    "success": False, "revision_required": True, "feedback": "Fix README."}}
            if node.id == "code" and calls[node.id] == 2:
                self.assertEqual(inputs["__revision__"]["defects"], defects)
            if node.id == "qa" and calls[node.id] == 1:
                return {"success": False, "revision_required": True, "defects": defects}
            return {"success": True}

        plan = json.dumps({"subtasks": [
            {**row("code", "coder"), "inputs": [], "outputs": ["app.py"]},
            {**row("docs", "coder", ("code",)), "inputs": ["app.py"], "outputs": ["README.md"]},
            {**row("other", "coder"), "inputs": [], "outputs": ["other.py"]},
            {**row("qa", "verifier", ("code", "docs", "other")),
             "inputs": ["app.py", "README.md", "other.py"], "outputs": []},
        ]})
        result = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler},
                                max_revisions=2).run(plan, "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["revision_count"], 2)
        self.assertEqual(calls, {"code": 2, "docs": 3, "other": 1, "qa": 2})

    def test_local_evidence_defect_reopens_source_owner(self):
        calls = Counter()
        defect = {"command": "Check HBM claim", "expected": "source supports claim",
                  "actual": "support missing", "files": ["sources.md"]}

        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == "deck" and calls[node.id] == 1:
                return {"success": False, "local_verification": {
                    "success": False, "revision_required": True, "defects": [defect]}}
            if node.id == "collect" and calls[node.id] == 2:
                self.assertEqual(inputs["__revision__"]["defects"], [defect])
            return {"success": True}

        plan = json.dumps({"subtasks": [
            {**row("collect", "coder"), "inputs": [], "outputs": ["sources.md"]},
            {**row("deck", "coder", ("collect",)), "inputs": ["sources.md"], "outputs": ["deck.html"]},
            {**row("unrelated", "coder"), "inputs": [], "outputs": ["other.md"]},
            {**row("qa", "verifier", ("collect", "deck", "unrelated")),
             "inputs": ["sources.md", "deck.html", "other.md"], "outputs": []},
        ]})
        result = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler}).run(plan, "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(calls, {"collect": 2, "deck": 2, "unrelated": 1, "qa": 1})

    def test_local_docs_defect_reopens_only_owner_and_its_consumers(self):
        calls = Counter()
        defect = {"command": "Check app startup", "expected": "Use the documented entry point",
                  "actual": "The app has no entry point", "files": ["app.py"]}

        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == "docs" and calls[node.id] == 1:
                return {"success": False, "local_verification": {
                    "success": False, "revision_required": True, "defects": [defect]}}
            if node.id == "code" and calls[node.id] == 2:
                self.assertEqual(inputs["__revision__"]["defects"], [defect])
            return {"success": True}

        plan = json.dumps({"subtasks": [
            {**row("code", "coder"), "inputs": [], "outputs": ["app.py"]},
            {**row("other", "coder"), "inputs": [], "outputs": ["config.md"]},
            {**row("docs", "coder", ("code", "other")), "inputs": ["app.py", "config.md"],
             "outputs": ["README.md"]},
            {**row("qa", "verifier", ("code", "docs", "other")),
             "inputs": ["app.py", "README.md", "config.md"], "outputs": []},
        ]})
        result = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler},
                                max_revisions=1).run(plan, "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(calls, {"code": 2, "other": 1, "docs": 2, "qa": 1})
        self.assertEqual(result["revision_count"], 1)

    def test_test_node_failure_repairs_code_before_docs_and_final_qa(self):
        calls = Counter()
        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == "tests" and calls[node.id] == 1:
                return {"success": False, "local_verification": {
                    "success": False, "revision_required": True,
                    "feedback": "Cancellation count: expected 1, actual 0; hour 14: expected 1, actual 2"}}
            if node.id == "code" and calls[node.id] == 2:
                self.assertIn("Cancellation count", inputs["__revision__"]["feedback"])
            return {"success": True}
        plan = json.dumps({"subtasks": [
            {**row("code", "coder"), "inputs": [], "outputs": ["app.py"]},
            {**row("tests", "coder", ("code",)), "inputs": ["app.py"], "outputs": ["test_app.py"]},
            {**row("docs", "coder", ("tests",)), "inputs": ["app.py", "test_app.py"], "outputs": ["README.md"]},
            {**row("qa", "verifier", ("docs",)), "inputs": ["app.py", "test_app.py", "README.md"], "outputs": []},
        ]})
        result = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler},
                                max_revisions=1).run(plan, "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(calls, {"code": 2, "tests": 2, "docs": 1, "qa": 1})

    def test_default_report_correction_reuses_research_and_private_draft(self):
        plan = json.dumps({"subtasks": [
            {**row("collect", "coder"), "inputs": [], "outputs": ["sources.md"]},
            {**row("draft", "coder", ("collect",)), "inputs": ["sources.md"], "outputs": ["deck.html"]},
            {**row("qa", "verifier", ("collect", "draft")), "inputs": ["sources.md", "deck.html"], "outputs": []},
        ]})
        for allowed in (False, True):
            with self.subTest(allowed=allowed):
                calls = Counter()
                evidence = {"success": True, "artifacts": {"sources.md": "Verified date announcement"}}

                def handler(node, inputs):
                    calls[node.id] += 1
                    if node.id == "collect":
                        if calls[node.id] == 1:
                            return {"success": False, "local_verification": {
                                "success": False, "revision_required": True, "feedback": "Find better evidence"}}
                        return evidence
                    if node.id == "draft":
                        self.assertEqual(inputs["collect"], evidence)
                        if calls[node.id] == 1:
                            return {"success": False, "revision_drafts": {"deck.html": "<p>Wrong claim</p>"},
                                    "local_verification": {"success": False, "revision_required": True, "defects": [
                                        {"command": "Match cited document", "expected": "Announcement date only",
                                         "actual": "Claimed results", "files": ["deck.html"]},
                                    ]}}
                        self.assertEqual(inputs["__revision_files__"], {"deck.html": "<p>Wrong claim</p>"})
                        self.assertTrue(inputs["__unpublished_revision__"])
                        return {"success": True, "artifacts": {"deck.html": "<p>Announcement date only</p>"}}
                    self.assertEqual(inputs["draft"]["artifacts"]["deck.html"], "<p>Announcement date only</p>")
                    return {"success": True}

                scheduler = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler},
                                            max_revisions=1)
                result = scheduler.run(plan, "task", metadata={"allow_report_correction": allowed})
                self.assertEqual(calls["collect"], 2)
                self.assertEqual(calls["draft"], 2 if allowed else 1)
                self.assertEqual(result["status"], "SUCCEEDED" if allowed else "FAILED")

    def test_report_correction_also_allows_one_bounded_extra_node_attempt(self):
        calls = Counter()
        defect = {"command": "Check a cited claim", "expected": "Exact supporting excerpt",
                  "actual": "Unsupported claim", "files": ["report.md"]}

        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == "write" and calls[node.id] < 3:
                return {"success": False, "revision_drafts": {"report.md": "Previous draft"},
                        "local_verification": {"success": False, "revision_required": True, "defects": [defect]}}
            return {"success": True}

        plan = json.dumps({"subtasks": [
            {**row("research", "coder"), "inputs": [], "outputs": ["sources.md"]},
            {**row("write", "coder", ("research",)), "inputs": ["sources.md"], "outputs": ["report.md"]},
            {**row("verify", "verifier", ("write",)), "inputs": ["report.md"], "outputs": []},
        ]})
        result = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler},
                                max_revisions=1).run(plan, "task", metadata={"allow_report_correction": True})
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(calls, {"research": 1, "write": 3, "verify": 1})
        self.assertEqual(result["revision_count"], 2)

    def test_repeated_failure_stops_at_budget(self):
        registry = self.setup_graph()
        counts = Counter()
        def handler(node, inputs):
            counts[node.id] += 1
            return {"success": node.id != "v", "revision_required": node.id == "v", "feedback": "bad"}
        plan = json.dumps({"subtasks": [row("c", "coder"), row("v", "verifier", ("c",))]})
        result = GraphScheduler(registry, {"coder": handler, "verifier": handler}).run(plan, "task")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(counts, {"c": 2, "v": 2})
        self.assertTrue(any(e.get("event_type") == "revision.exhausted" for e in result["events"]))

    def test_local_review_retries_only_the_failed_coder_before_downstream(self):
        calls = []

        def handler(node, inputs):
            calls.append(node.id)
            if node.id == "impl" and "__revision__" not in inputs:
                return {"success": False, "local_verification": {
                    "success": False, "revision_required": True, "feedback": "处理零重量物品"}}
            if node.id == "impl":
                self.assertEqual(inputs["__revision__"]["feedback"], "处理零重量物品")
            return {"success": True}

        plan = json.dumps({"subtasks": [
            row("base", "coder"), row("impl", "coder", ("base",)),
            row("final", "verifier", ("impl",)),
        ]})
        result = GraphScheduler(self.setup_graph(), {"coder": handler, "verifier": handler}).run(plan, "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["revision_count"], 1)
        self.assertEqual(calls, ["base", "impl", "impl", "final"])

    def test_api_error_and_unmarked_failure_do_not_trigger_revision(self):
        for crash in (False, True):
            registry = self.setup_graph()
            counts = Counter()
            def handler(node, inputs):
                counts[node.id] += 1
                if node.id == "v" and crash:
                    raise ValueError("API")
                return {"success": node.id != "v"}
            result = GraphScheduler(registry, {"coder": handler, "verifier": handler}).run(
                json.dumps({"subtasks": [row("c", "coder"), row("v", "verifier", ("c",))]}), "task")
            self.assertEqual(result["revision_count"], 0)
            self.assertEqual(counts["c"], 1)

    def test_negotiation_reopens_and_receives_revision_feedback(self):
        registry = self.setup_graph()
        router = MessageRouter(registry)
        chat = router.create_conversation("supervisor", Conversation(("supervisor", "coder", "verifier")))
        clients = {r: ScriptedClient(['{"name":"accept_task","arguments":{}}']*2) for r in ("coder", "verifier")}
        clients["supervisor"] = ScriptedClient([])
        negotiator = Negotiator(router, chat.id, clients)
        counts = Counter()
        def handler(node, inputs):
            counts[node.id] += 1
            return {"success": node.id != "v" or counts[node.id] == 2,
                    "revision_required": node.id == "v" and counts[node.id] == 1, "feedback": "fix"}
        result = GraphScheduler(registry, {"coder": handler, "verifier": handler}, negotiator=negotiator).run(
            json.dumps({"subtasks": [row("c", "coder"), row("v", "verifier", ("c",))]}), "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertIn("fix", json.dumps(negotiator.visible_messages("coder", "task")))

    def test_delegated_child_results_are_regenerated(self):
        registry = self.setup_graph()
        router = MessageRouter(registry)
        chat = router.create_conversation("supervisor", Conversation(("supervisor", "coder", "researcher", "verifier")))
        accept = '{"name":"accept_task","arguments":{}}'
        clients = {"coder": ScriptedClient([
            '{"name":"delegate_task","arguments":{"goal":"analyze","capability":"researcher","acceptance_criteria":["done"]}}', accept, accept]),
            "researcher": ScriptedClient([accept]*2), "verifier": ScriptedClient([accept]*2), "supervisor": ScriptedClient([])}
        counts = Counter()
        def handler(node, inputs):
            counts[node.assigned_agent_id] += 1
            return {"success": node.assigned_agent_id != "verifier" or counts["verifier"] == 2,
                "revision_required": node.assigned_agent_id == "verifier" and counts["verifier"] == 1,
                "feedback": "redo", "version": counts[node.assigned_agent_id]}
        result = GraphScheduler(registry, {r: handler for r in ("coder", "researcher", "verifier")},
            negotiator=Negotiator(router, chat.id, clients)).run(json.dumps({"subtasks": [
                row("c", "coder"), row("v", "verifier", ("c",))]}), "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(len(result["subtasks"]), 3)
        self.assertEqual(counts, {"researcher": 2, "coder": 2, "verifier": 2})
