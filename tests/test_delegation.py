import json
import unittest
from unittest.mock import Mock
from src.llm.scripted import ScriptedClient
from src.orchestration.models import AgentProfile, Conversation
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.orchestration.negotiation import Negotiator, parse_negotiation
from src.orchestration.scheduler import GraphScheduler


def act(name, **args):
    return json.dumps({"name": name, "arguments": args})


def delegation(capability="researcher"):
    return act("delegate_task", goal="分析输入", capability=capability, acceptance_criteria=["给出建议"])


class DelegationTests(unittest.TestCase):
    def run_team(self, coder_actions, researcher_actions, **limits):
        registry = AgentRegistry()
        for role in ("supervisor", "coder", "researcher", "verifier"):
            registry.register(AgentProfile(role, role, (role,), ("delegate_task",)))
        router = MessageRouter(registry)
        chat = router.create_conversation("supervisor", Conversation(("supervisor", "coder", "researcher", "verifier")))
        clients = {"supervisor": ScriptedClient([]), "coder": Mock(wraps=ScriptedClient(coder_actions)),
            "researcher": ScriptedClient(researcher_actions), "verifier": ScriptedClient([act("accept_task")])}
        negotiator = Negotiator(router, chat.id, clients)
        calls = []
        def handle(node, inputs):
            calls.append((node.assigned_agent_id, inputs))
            return {"success": True, "feedback": "执行证据"}
        rows = [{"id": "parent", "goal": "code", "capability": "coder", "dependencies": [], "acceptance_criteria": ["done"]},
                {"id": "final", "goal": "review", "capability": "verifier", "dependencies": ["parent"], "acceptance_criteria": ["done"]}]
        result = GraphScheduler(registry, {role: handle for role in ("coder", "researcher", "verifier")},
            negotiator=negotiator, **limits).run(json.dumps({"subtasks": rows}), "task")
        return result, calls, clients

    def test_child_executes_before_parent_and_final_receives_evidence(self):
        result, calls, _ = self.run_team([delegation(), act("accept_task")], [act("accept_task")])
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual([c[0] for c in calls], ["researcher", "coder", "verifier"])
        child = result["subtasks"][2]
        self.assertEqual(child["parent_subtask_id"], "parent")
        self.assertEqual(child["delegation_depth"], 1)
        self.assertIn(child["id"], calls[1][1])
        self.assertIn(child["id"], calls[2][1]["parent"]["delegated_results"])
        self.assertEqual(result["subtasks"][0]["attempt_count"], 1)
        self.assertTrue(any(e["status"] == "WAITING_DEPENDENCY" for e in result["events"]))

    def test_child_rejection_returns_to_parent_and_is_not_hidden(self):
        result, calls, clients = self.run_team([delegation(), act("accept_task")], [act("reject_task", reason="无法完成")])
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual([c[0] for c in calls], ["coder", "verifier"])
        self.assertIn("无法完成", json.dumps(clients["coder"].complete.call_args.args[0], ensure_ascii=False))

    def test_limits_and_self_delegation_return_error_without_child(self):
        for limits, action in (({"max_tasks": 2}, delegation()),
                               ({"max_delegation_depth": 0}, delegation()),
                               ({"max_delegations_per_task": 0}, delegation()),
                               ({}, delegation("coder")), ({}, delegation("missing"))):
            with self.subTest(limits=limits, action=action):
                result, calls, _ = self.run_team([action, act("accept_task")], [], **limits)
                self.assertEqual(len(result["subtasks"]), 2)
                self.assertEqual([c[0] for c in calls], ["coder", "verifier"])

    def test_nested_delegation_stops_at_depth_limit(self):
        result, calls, _ = self.run_team([delegation(), act("accept_task")],
            [delegation("coder"), act("accept_task")], max_delegation_depth=1)
        self.assertEqual(len(result["subtasks"]), 3)
        self.assertEqual([c[0] for c in calls], ["researcher", "coder", "verifier"])

    def test_invalid_delegate_schema_is_rejected(self):
        for criteria in ([], "done", [1]):
            with self.assertRaises(ValueError):
                parse_negotiation(act("delegate_task", goal="g", capability="researcher", acceptance_criteria=criteria))
