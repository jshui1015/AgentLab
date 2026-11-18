import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application.test_model import BoundedTestClient, RequestBudget, TestSettings, load_test_settings
from src.config import load_settings
from src.llm.deepseek import DeepSeekClient, ModelAPIError


class TestModelBudgetTests(unittest.TestCase):
    def test_test_key_is_not_loaded_by_regular_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".env").write_text("NLP_TEST_NAME=fixture\nNLP_TEST_API_KEY=test-only-secret\n"
                                       "NLP_TEST_MODEL=deepseek-flash\nNLP_TEST_TRACKING_ID=example\n")
            regular = load_settings(root, environ={})
            testing = load_test_settings(root)
            self.assertEqual(regular.api_key, "")
            self.assertEqual(regular.provider, "mock")
            self.assertEqual(testing.api_key, "test-only-secret")
            self.assertTrue(testing.test_only)
            self.assertEqual(testing.test_name, "fixture")
            self.assertNotIn("test-only-secret", repr(testing))

    def test_http_budget_and_output_limit_apply_without_storing_credentials(self):
        settings = TestSettings(api_key="test-only-secret", model="deepseek-flash", base_url="https://api.deepseek.com")
        budget = RequestBudget(limit=2, max_output_tokens=128)
        client = BoundedTestClient(settings, budget)
        payloads = []
        def response(request, timeout):
            payloads.append(json.loads(request.data))
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"ok":true}'}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 4}}
        with patch.object(DeepSeekClient, "_read_response", side_effect=response) as network:
            client.complete_json([{"role": "user", "content": "Return JSON"}])
            client.complete_json([{"role": "user", "content": "Return JSON"}])
            with self.assertRaisesRegex(ModelAPIError, "预算已用完"):
                client.complete_json([{"role": "user", "content": "Return JSON"}])
            self.assertEqual(network.call_count, 2)
        self.assertEqual([row["max_tokens"] for row in payloads], [128, 128])
        self.assertEqual(budget.snapshot()["http_calls"], 2)
        self.assertEqual(budget.snapshot()["calls"][0]["prompt_tokens"], 10)
        self.assertNotIn("test-only-secret", json.dumps(budget.snapshot()))

    def test_arbitrary_test_provider_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".env").write_text("NLP_TEST_PROVIDER=unsupported\n")
            with self.assertRaises(ValueError):
                load_test_settings(Path(folder))
