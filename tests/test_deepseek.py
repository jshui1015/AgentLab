import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from src.cli.main import create_agent, run_demo
from src.config import Settings, load_settings
from src.llm.deepseek import DeepSeekClient, ModelAPIError, _NoRedirect
from src.llm.scripted import word_count_client
from src.orchestration.models import Action, Task


EXPECTED_REPORT = "# 词频统计\n\n- agent: 2\n- team: 1\n"


def word_count_task(folder):
    workspace = Path(folder)
    (workspace / "input.txt").write_text("agent team agent\n", encoding="utf-8")
    return Task("word count", workspace, name="word_count",
                input_files=("input.txt",), output_files=("result.md",),
                validator="word_count")


def response_for(content, finish_reason="stop"):
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = json.dumps({
        "choices": [{"finish_reason": finish_reason, "message": {"content": content}}]
    }).encode("utf-8")
    return response


class DeepSeekTests(unittest.TestCase):
    def test_json_mode_recovers_only_a_single_unmatched_trailing_brace(self):
        client = DeepSeekClient("unit-test-key")
        messages = [{"role": "user", "content": "Return JSON."}]
        for reply, expected in (
            ('{"name":"finish"} }', '{"name":"finish"}'),
            ('{"name":"finish"} {"name":"write_file"}', '{"name":"finish"} {"name":"write_file"}'),
            ('{"name":"finish","name":"write_file"}}', '{"name":"finish","name":"write_file"}'),
        ):
            with self.subTest(reply=reply), patch.object(client._opener, "open", return_value=response_for(reply)):
                self.assertEqual(client.complete_json(messages), expected)

    def test_request_uses_official_endpoint_auth_and_json_mode(self):
        client = DeepSeekClient("unit-test-key")
        messages = [{"role": "user", "content": "返回 JSON 动作"}]
        with patch.object(client._opener, "open", return_value=response_for('{"name":"finish"}')) as call:
            self.assertEqual(client.complete_json(messages), '{"name":"finish"}')
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer unit-test-key")
        payload = json.loads(request.data)
        self.assertEqual(payload["messages"], messages)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertFalse(payload["stream"])
        self.assertEqual(call.call_args.kwargs["timeout"], 90)

    def test_configuration_fails_before_any_request(self):
        for kwargs in (
            {"api_key": ""}, {"api_key": "contains space"},
            {"api_key": "test", "model": ""},
            {"api_key": "test", "base_url": "http://api.deepseek.com"},
            {"api_key": "test", "base_url": "https://example.com"},
            {"api_key": "test", "base_url": "https://api.deepseek.com?key=test"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                DeepSeekClient(**kwargs)
        self.assertEqual(DeepSeekClient("test", base_url="https://api.deepseek.com/v1/").endpoint,
                         "https://api.deepseek.com/v1/chat/completions")

    def test_redirect_is_not_followed(self):
        self.assertIsNone(_NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com"))

    def test_http_error_does_not_expose_response_body_or_key(self):
        for status in (400, 401, 402, 429, 500, 503):
            with self.subTest(status=status):
                client = DeepSeekClient("unit-test-key")
                error = HTTPError(client.endpoint, status, "", {}, io.BytesIO(b"unit-test-key"))
                with patch.object(client._opener, "open", side_effect=error) as call:
                    with self.assertRaises(ModelAPIError) as caught:
                        client.complete([])
                self.assertIn(str(status), str(caught.exception))
                self.assertNotIn("unit-test-key", str(caught.exception))
                self.assertEqual(call.call_count, 1)

    def test_network_failure_is_bounded_and_readable(self):
        for error in (TimeoutError(), URLError("test network error")):
            client = DeepSeekClient("test")
            with patch.object(client._opener, "open", side_effect=error) as call:
                with self.assertRaisesRegex(ModelAPIError, "连接失败或超时"):
                    client.complete([])
            self.assertEqual(call.call_count, 1)

    def test_json_transport_timeout_retries_once_before_returning_an_action(self):
        client = DeepSeekClient("test")
        with patch.object(client._opener, "open", side_effect=[TimeoutError(), response_for('{"name":"finish"}')]) as call:
            self.assertEqual(client.complete_json([]), '{"name":"finish"}')
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args.kwargs["timeout"], 90)

    def test_rejects_empty_truncated_or_malformed_responses(self):
        for response in (response_for(""), response_for(None), response_for("partial", "length")):
            client = DeepSeekClient("test")
            with patch.object(client._opener, "open", return_value=response):
                with self.assertRaises(ModelAPIError):
                    client.complete([])
        for raw in (b"invalid json", b"{}", b'{"choices":[]}'):
            client = DeepSeekClient("test")
            response = response_for("")
            response.read.return_value = raw
            with patch.object(client._opener, "open", return_value=response):
                with self.assertRaises(ModelAPIError):
                    client.complete([])

    def test_offline_modes_do_not_construct_http_client(self):
        with patch("src.orchestration.runtime.DeepSeekClient") as client:
            create_agent("mock", Settings())
            create_agent("json-mock", Settings())
        client.assert_not_called()

    def test_deepseek_config_is_supported_but_provider_must_match(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = load_settings(Path(folder), {
                "AGENTLAB_AGENT": "deepseek", "LLM_PROVIDER": "deepseek",
                "LLM_API_KEY": "unit-test-key",
            })
        self.assertIsInstance(create_agent("deepseek", settings).client, DeepSeekClient)
        with self.assertRaisesRegex(ValueError, "LLM_PROVIDER"):
            create_agent("deepseek", Settings(api_key="test"))

    def test_api_failure_is_recorded_without_executing_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            task = word_count_task(folder)
            agent = create_agent("deepseek", Settings(provider="deepseek", api_key="unit-test-key"))
            runner = Mock()
            with patch.object(agent.client._opener, "open", side_effect=TimeoutError()):
                result = run_demo(task, agent=agent, runner=runner)
            self.assertEqual(result["status"], "FAILED")
            self.assertEqual(result["events"], [])
            self.assertNotIn("unit-test-key", (Path(folder) / "run.json").read_text(encoding="utf-8"))
            runner.run_python.assert_not_called()

    def test_finish_cannot_skip_required_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            task = word_count_task(folder)
            (Path(folder) / "result.md").write_text(EXPECTED_REPORT, encoding="utf-8")
            agent = Mock()
            agent.next_action.return_value = Action("finish")
            result = run_demo(task, agent=agent, runner=Mock())
            self.assertEqual(result["status"], "FAILED")
            self.assertIn("尚无成功执行记录", result["error"])

    def test_mock_http_response_runs_through_real_docker(self):
        responses = word_count_client()
        agent = create_agent("deepseek", Settings(provider="deepseek", api_key="unit-test-key"))
        with tempfile.TemporaryDirectory(prefix="agentlab-http-smoke-") as folder:
            task = word_count_task(folder)
            with patch.object(agent.client._opener, "open",
                              side_effect=lambda *args, **kwargs: response_for(responses.complete([]))) as call:
                result = run_demo(task, agent=agent)
            self.assertEqual(result["status"], "SUCCEEDED", result["error"])
            self.assertEqual(call.call_count, 4)
            self.assertEqual((Path(folder) / "result.md").read_text(encoding="utf-8"), EXPECTED_REPORT)


if __name__ == "__main__":
    unittest.main()
