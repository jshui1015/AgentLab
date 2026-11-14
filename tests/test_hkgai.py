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
from src.agents.json_agent import JsonAgent
from src.llm.deepseek import ModelAPIError
from src.orchestration.models import Task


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
        self.assertEqual(payload["max_tokens"], 8192)
        self.assertEqual(client._opener.open.call_args.kwargs["timeout"], 90)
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

    def test_truncated_response_is_not_executed(self):
        client = HKGAIClient("test-only", max_tokens=4096)
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({"choices": [{"finish_reason": "length",
            "message": {"content": '{"name":"write_file"'}}]}).encode()
        client._opener = Mock()
        client._opener.open.return_value = response
        with self.assertRaisesRegex(ModelAPIError, "截断"):
            client.complete([])
        payload = json.loads(client._opener.open.call_args.args[0].data)
        self.assertEqual(payload["max_tokens"], 4096)

    def test_response_budget_must_be_positive_integer(self):
        for value in (0, -1, True, "8192"):
            with self.assertRaises(ValueError):
                HKGAIClient("test-only", max_tokens=value)

    def test_empty_response_retries_in_json_mode_with_previous_tool_result(self):
        from src.orchestration.models import ToolResult

        client = HKGAIClient("test-only")
        client._opener = Mock()
        responses = []
        for content in ("", '{"name":"finish","arguments":{}}'):
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = json.dumps({"choices": [{
                "finish_reason": "stop", "message": {"content": content}
            }]}).encode()
            responses.append(response)
        client._opener.open.side_effect = responses
        action = JsonAgent(client).next_action(Task("写程序", Path(".")), ToolResult(True, output="tests passed"))
        self.assertEqual(action.name, "finish")
        self.assertEqual(client._opener.open.call_count, 2)
        payload = json.loads(client._opener.open.call_args.args[0].data)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(payload["max_tokens"], 8192)
        self.assertIn("tests passed", payload["messages"][-2]["content"])

    def test_coder_retries_length_stop_once_with_shorter_action_instruction(self):
        client = HKGAIClient("test-only")
        client._opener = Mock()
        for second_reason in ("stop", "length", "content_filter"):
            with self.subTest(second_reason=second_reason):
                responses = []
                for reason in ("length", second_reason):
                    response = Mock()
                    response.__enter__ = Mock(return_value=response)
                    response.__exit__ = Mock(return_value=False)
                    response.read.return_value = json.dumps({"choices": [{
                        "finish_reason": reason, "message": {"content":
                            '{"name":"write_file","arguments":{"path":"a.py","content":"print(1)"}}'
                            if reason == "stop" else "PARTIAL_UNTRUSTED"}
                    }]}).encode()
                    responses.append(response)
                client._opener.open.reset_mock()
                client._opener.open.side_effect = responses
                agent = JsonAgent(client)
                task = Task("写一个程序", Path("."))
                if second_reason == "stop":
                    self.assertEqual(agent.next_action(task, None).name, "write_file")
                else:
                    with self.assertRaises(ModelAPIError):
                        agent.next_action(task, None)
                self.assertEqual(client._opener.open.call_count, 2)
                payload = json.loads(client._opener.open.call_args.args[0].data)
                self.assertEqual(payload["response_format"], {"type": "json_object"})
                self.assertEqual(payload["max_tokens"], 16384)
                self.assertEqual(client.max_tokens, 8192)
                retry = payload["messages"]
                self.assertIn("上一响应被截断", retry[-1]["content"])
                self.assertNotIn("PARTIAL_UNTRUSTED", str(retry))
