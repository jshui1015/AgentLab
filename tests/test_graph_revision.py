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
