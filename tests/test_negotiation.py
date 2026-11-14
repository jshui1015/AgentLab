import json
import unittest
from unittest.mock import Mock
from src.llm.scripted import ScriptedClient
from src.orchestration.models import AgentProfile, Conversation, Message
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.orchestration.negotiation import Negotiator, parse_negotiation
from src.orchestration.scheduler import GraphScheduler


def action(name, **arguments):
    return json.dumps({"name": name, "arguments": arguments})


class NegotiationTests(unittest.TestCase):
    def setup_team(self, responses, rounds=4):
        registry = AgentRegistry()
        for role in ("supervisor", "coder", "researcher"):
            registry.register(AgentProfile(role, role, (role,)))
        router = MessageRouter(registry)
        chat = router.create_conversation("supervisor", Conversation(("supervisor", "coder", "researcher")))
        clients = {"coder": Mock(wraps=ScriptedClient(responses)),
                   "supervisor": Mock(wraps=ScriptedClient([])),
                   "researcher": Mock(wraps=ScriptedClient(["请检查输入编码"]))}
        negotiator = Negotiator(router, chat.id, clients, rounds)
        return registry, router, chat, clients, negotiator

    def plan(self):
        return json.dumps({"subtasks": [{"id": "a", "goal": "code", "capability": "coder",
            "dependencies": [], "acceptance_criteria": ["done"]}]})

    def test_truncated_response_retries_without_executing_action(self):
        from src.llm.hkgai import HKGAIResponseTruncated
        registry, _, _, clients, negotiate = self.setup_team([])
        clients['coder'].complete.side_effect = [HKGAIResponseTruncated('truncated'), action('accept_task')]
        handler = Mock(return_value={'success': True})
        result = GraphScheduler(registry, {'coder': handler}, negotiator=negotiate).run(self.plan(), 'task')
        self.assertEqual(result['status'], 'SUCCEEDED')
        handler.assert_called_once()
        self.assertEqual(clients['coder'].complete.call_count, 2)
        self.assertEqual(sum(e.get('event_type') == 'negotiation.response.truncated' for e in negotiate.events), 1)

    def test_twice_truncated_never_executes(self):
        from src.llm.hkgai import HKGAIResponseTruncated
        registry, _, _, clients, negotiate = self.setup_team([])
        clients['coder'].complete.side_effect = HKGAIResponseTruncated('truncated')
        handler = Mock()
        result = GraphScheduler(registry, {'coder': handler}, negotiator=negotiate).run(self.plan(), 'task')
        self.assertEqual(result['status'], 'FAILED')
        handler.assert_not_called()

    def test_accept_runs_handler(self):
        registry, _, _, _, negotiate = self.setup_team([action("accept_task")])
        handler = Mock(return_value={"success": True})
        result = GraphScheduler(registry, {"coder": handler}, negotiator=negotiate).run(self.plan(), "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        handler.assert_called_once()

    def test_reject_never_executes_and_cancels_downstream(self):
        registry, _, _, _, negotiate = self.setup_team([action("reject_task", reason="缺权限")])
        handler = Mock()
        plan = json.loads(self.plan())
        plan["subtasks"].append(dict(plan["subtasks"][0], id="b", dependencies=["a"]))
        result = GraphScheduler(registry, {"coder": handler}, negotiator=negotiate).run(json.dumps(plan), "task")
        self.assertEqual([n["status"] for n in result["subtasks"]], ["FAILED", "CANCELLED"])
        self.assertEqual(result["subtasks"][0]["attempt_count"], 0)
        handler.assert_not_called()

    def test_help_returns_advice_and_scopes_private_messages(self):
        registry, router, chat, clients, negotiate = self.setup_team([
            action("request_help", recipient_id="researcher", question="编码?"), action("accept_task")])
        router.send("supervisor", Message(chat.id, "supervisor", ("coder",), "coder-only-secret", task_id="task"))
        result = GraphScheduler(registry, {"coder": lambda *a: {"success": True}}, negotiator=negotiate).run(self.plan(), "task")
        self.assertEqual(result["status"], "SUCCEEDED")
        helper_input = clients["researcher"].complete.call_args.args[0]
        self.assertNotIn("coder-only-secret", json.dumps(helper_input))
        self.assertIn("请检查输入编码", json.dumps(clients["coder"].complete.call_args.args[0], ensure_ascii=False))

    def test_message_is_delivered_only_to_recipient(self):
        registry, router, chat, _, negotiate = self.setup_team([
            action("send_message", recipient_id="researcher", content="hello"), action("accept_task")])
        GraphScheduler(registry, {"coder": lambda *a: {"success": True}}, negotiator=negotiate).run(self.plan(), "task")
        self.assertIn("hello", [m.content for m in router.inbox("researcher", chat.id)])
        self.assertNotIn("hello", [m.content for m in router.history("supervisor", chat.id)])

    def test_round_limit_and_unknown_recipient_block_execution(self):
        for response in (action("send_message", recipient_id="researcher", content="hello"),
                         action("request_help", recipient_id="outsider", question="help")):
            registry, _, _, _, negotiate = self.setup_team([response], rounds=1)
            handler = Mock()
            result = GraphScheduler(registry, {"coder": handler}, negotiator=negotiate).run(self.plan(), "task")
            self.assertEqual(result["status"], "FAILED")
            handler.assert_not_called()

    def test_malformed_or_spoofed_actions_rejected(self):
        for response in ('{}', action("accept_task", sender_id="other"),
                         action("send_message", recipient_id="coder", content="")):
            with self.assertRaises(ValueError):
                parse_negotiation(response)
