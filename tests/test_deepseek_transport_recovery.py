import unittest
from unittest.mock import patch
from http.client import IncompleteRead
from src.llm.deepseek import DeepSeekClient, ModelAPIError
class TransportRecoveryTests(unittest.TestCase):
    def test_incomplete_response_is_retried_before_action_parsing(self):
        client=DeepSeekClient("test-key")
        data={"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}
        with patch.object(client,"_read_response",side_effect=[IncompleteRead(b""),data]) as read:
            self.assertEqual(client.complete_json([]),"{}")
        self.assertEqual(read.call_count,2)
    def test_repeated_incomplete_read_is_bounded(self):
        client=DeepSeekClient("test-key")
        with patch.object(client,"_read_response",side_effect=IncompleteRead(b"")) as read:
            with self.assertRaises(ModelAPIError):client.complete_json([])
        self.assertEqual(read.call_count,2)

    def test_service_busy_retries_but_authentication_does_not(self):
        from urllib.error import HTTPError
        data={"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}
        for code,expected in [(503,2),(401,1),(402,1)]:
            client=DeepSeekClient("test-key")
            with patch.object(client,"_read_response",side_effect=[HTTPError("https://api.deepseek.com",code,"error",{},None),data]) as read:
                if code==503:self.assertEqual(client.complete_json([]),"{}")
                else:
                    with self.assertRaises(ModelAPIError):client.complete_json([])
            self.assertEqual(read.call_count,expected)
