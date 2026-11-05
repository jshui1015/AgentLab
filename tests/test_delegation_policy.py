import json
import unittest
from src.orchestration.delegation_policy import DelegationPolicy
from src.orchestration.models import AgentProfile, Conversation
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.orchestration.negotiation import Negotiator
from src.orchestration.scheduler import GraphScheduler
from src.llm.scripted import ScriptedClient


class DelegationPolicyTests(unittest.TestCase):
    def test_permission_and_role_and_capability_are_all_required(self):
        policy = DelegationPolicy()
        coder = AgentProfile("c", "coder", ("coder",), ("delegate_task",))
        researcher = AgentProfile("r", "researcher", ("researcher",), ("delegate_task",))
        self.assertTrue(policy.allows(coder, researcher, "researcher"))
        self.assertFalse(policy.allows(researcher, coder, "coder"))
        self.assertFalse(policy.allows(AgentProfile("c", "coder"), researcher, "researcher"))
        self.assertFalse(policy.allows(coder, AgentProfile("r", "researcher"), "researcher"))
        self.assertFalse(policy.allows(coder, AgentProfile("r", "coder", ("researcher",)), "researcher"))
        self.assertFalse(policy.allows(coder, coder, "coder"))
        self.assertFalse(DelegationPolicy(set()).allows(coder, researcher, "researcher"))

    def run_graph(self, grants, receiver_role="researcher"):
        registry = AgentRegistry()
        registry.register(AgentProfile("coder", "coder", ("coder",), grants))
        registry.register(AgentProfile("researcher", receiver_role, ("researcher",)))
        registry.register(AgentProfile("supervisor", "supervisor"))
        router = MessageRouter(registry)
        chat = router.create_conversation("supervisor", Conversation(("supervisor", "coder", "researcher")))
        clients = {"coder": ScriptedClient([
            '{"name":"delegate_task","arguments":{"goal":"analyze","capability":"researcher","acceptance_criteria":["done"]}}',
            '{"name":"accept_task","arguments":{}}']),
            "researcher": ScriptedClient(['{"name":"accept_task","arguments":{}}']),
            "supervisor": ScriptedClient([])}
        negotiate = Negotiator(router, chat.id, clients)
        calls = []
        def handler(node, inputs):
            calls.append(node.assigned_agent_id)
            return {"success": True}
        plan = json.dumps({"subtasks": [{"id":"p", "goal":"code", "capability":"coder",
            "dependencies":[], "acceptance_criteria":["done"]}]})
        result = GraphScheduler(registry, {"coder":handler, "researcher":handler}, negotiator=negotiate).run(plan,"task")
        return result, calls

    def test_missing_grant_does_not_create_or_execute_child(self):
        result, calls = self.run_graph(())
        self.assertEqual(calls, ["coder"])
        self.assertEqual(len(result["subtasks"]), 1)
        self.assertTrue(any(e.get("event_type") == "delegation.denied" for e in result["events"]))

    def test_capability_cannot_bypass_receiver_role(self):
        result, calls = self.run_graph(("delegate_task",), receiver_role="coder")
        self.assertEqual(calls, ["coder"])
        self.assertEqual(len(result["subtasks"]), 1)

    def test_authorized_delegation_has_audit_record(self):
        result, calls = self.run_graph(("delegate_task",))
        self.assertEqual(calls, ["researcher", "coder"])
        self.assertTrue(any(e.get("event_type") == "delegation.authorized" for e in result["events"]))
