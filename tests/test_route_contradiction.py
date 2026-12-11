import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.application import conversation_service as service


class FakeClient:
    def __init__(self, reply):
        self.reply = reply

    def complete_json(self, messages):
        return json.dumps(self.reply)


def classify(reply, text, pending):
    agent = SimpleNamespace(client=FakeClient(reply))
    settings = SimpleNamespace(provider='deepseek')
    with patch('src.config.load_settings', return_value=settings), \
            patch('src.orchestration.runtime.create_agent', return_value=agent):
        return service._classify(text, None, pending=pending)


PENDING = {'request': 'Build a simulated investment proposal', 'question': 'Objective, horizon, risk?', 'answers': []}


class ContradictoryRouteTests(unittest.TestCase):
    def reply(self, **extra):
        return {'kind': 'answer', 'action': 'none', 'target': 'current', 'answers_pending': True,
                'question': '', 'execution_authorization': 'not_requested', **extra}

    def test_pending_clarification_answer_becomes_work(self):
        route = classify(self.reply(), 'Objective: growth. Horizon: 10 years. Risk: high.', PENDING)
        self.assertEqual(route['kind'], 'new')
        self.assertTrue(route['answers_pending'])
        self.assertEqual(route['execution_authorization'], 'allowed')
        self.assertIn('Build a simulated investment proposal', route['request'])

    def test_answer_without_pending_stays_answer(self):
        route = classify(self.reply(answers_pending=False), 'What is an ETF?', None)
        self.assertEqual(route['kind'], 'answer')

    def test_deferred_authorization_is_not_overridden(self):
        route = classify(self.reply(execution_authorization='deferred'), 'Wait, do not build yet.', PENDING)
        self.assertEqual(route['kind'], 'answer')


if __name__ == '__main__':
    unittest.main()
