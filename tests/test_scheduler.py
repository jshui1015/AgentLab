import json
import unittest
from unittest.mock import Mock
from src.orchestration.models import AgentProfile
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler


def node(identity, dependencies=(), capability="coding"):
    return {"id": identity, "goal": identity, "capability": capability,
            "dependencies": list(dependencies), "acceptance_criteria": ["done"]}


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.registry = AgentRegistry()
        self.registry.register(AgentProfile("coder", "coder", ("coding",)))

    def test_out_of_order_plan_runs_by_dependencies(self):
        calls = []
        def handler(task, results):
            calls.append(task.id)
            self.assertEqual(set(results), set(task.dependencies))
            return {"success": True}
        result = GraphScheduler(self.registry, {"coder": handler}).run(json.dumps({"subtasks": [
            node("last", ("left", "right")), node("left"), node("right")]}), "task")
        self.assertEqual(calls, ["left", "right", "last"])
        self.assertEqual(result["status"], "SUCCEEDED")

    def test_invalid_graph_has_no_execution(self):
        handler = Mock()
        bad = [[node("a", ("missing",))], [node("a", ("a",))],
               [node("a", ("b",)), node("b", ("a",))], [node("a"), node("a")],
               [node("a", capability="unknown")], []]
        for rows in bad:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                GraphScheduler(self.registry, {"coder": handler}).run(json.dumps({"subtasks": rows}), "task")
        handler.assert_not_called()

    def test_failure_cancels_dependents_but_not_independent_branch(self):
        handler = Mock(side_effect=[RuntimeError("failure"), {"success": True}])
        result = GraphScheduler(self.registry, {"coder": handler}).run(json.dumps({"subtasks": [
            node("a"), node("b", ("a",)), node("c")]}), "task")
        self.assertEqual([n["status"] for n in result["subtasks"]], ["FAILED", "CANCELLED", "SUCCEEDED"])
        self.assertEqual(result["status"], "FAILED")

    def test_budget_and_unbound_handler_rejected_before_execution(self):
        for scheduler in (GraphScheduler(self.registry, {}, 8), GraphScheduler(self.registry, {}, 1)):
            with self.assertRaises(ValueError):
                scheduler.run(json.dumps({"subtasks": [node("a"), node("b")]}), "task")

    def test_non_boolean_success_is_failure(self):
        result = GraphScheduler(self.registry, {"coder": lambda *args: {"success": "yes"}}).run(
            json.dumps({"subtasks": [node("a")]}), "task")
        self.assertEqual(result["status"], "FAILED")
