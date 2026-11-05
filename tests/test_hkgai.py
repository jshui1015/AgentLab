import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

from src.config import load_settings
from src.cli.main import create_agent
from src.llm.hkgai import HKGAIClient
from src.llm.deepseek import ModelAPIError


class HKGAITests(unittest.TestCase):
    def test_teacher_aliases_do_not_reuse_old_key(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = load_settings(Path(folder), {
                "AI_REVIEW_BASE_URL": "https://api1.hkgai.net/v1",
                "LLM_API_KEY": "old-deepseek-key"})
        self.assertEqual(settings.provider, "hkgai")
        self.assertEqual(settings.api_key, "")
        with self.assertRaises(ValueError):
            create_agent("hkgai", settings)

    def test_request_and_response(self):
        client = HKGAIClient("test-only")
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({"choices": [{"finish_reason": "stop",
            "message": {"content": '{"name":"finish","arguments":{}}'}}]}).encode()
        client._opener = Mock()
        client._opener.open.return_value = response
        self.assertIn("finish", client.complete([{"role": "user", "content": "test"}]))
        request = client._opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api1.hkgai.net/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-only")
        payload = json.loads(request.data)
        self.assertNotIn("thinking", payload)
        self.assertNotIn("response_format", payload)

    def test_error_does_not_expose_body(self):
        client = HKGAIClient("test-only")
        client._opener = Mock()
        client._opener.open.side_effect = HTTPError(client.endpoint, 401, "secret", {}, io.BytesIO(b"secret"))
        with self.assertRaises(ModelAPIError) as result:
            client.complete([])
        self.assertNotIn("secret", str(result.exception))

    def test_reject_untrusted_url(self):
        with self.assertRaises(ValueError):
            HKGAIClient("test-only", base_url="https://example.com/v1")
