import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.config import load_settings, Settings
from src.llm.deepseek import DeepSeekClient, ModelResponseTruncated
from src.llm.hkgai import HKGAIResponseTruncated
from src.application import chat
from tests.test_deepseek import response_for

class ProviderSwitchTests(unittest.TestCase):
    def test_coexisting_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            root.joinpath('.env').write_text('LLM_PROVIDER=deepseek\nLLM_MODEL=ds\nLLM_API_KEY=ds-key\nLLM_BASE_URL=https://api.deepseek.com\nAI_REVIEW_MODEL=hk\nAI_REVIEW_API_KEY=hk-key\nAI_REVIEW_BASE_URL=https://api1.hkgai.net/v1\n')
            ds=load_settings(root,{})
            self.assertEqual((ds.provider,ds.model,ds.api_key),('deepseek','ds','ds-key'))
            hk=load_settings(root,{'LLM_PROVIDER':'hkgai'})
            self.assertEqual((hk.provider,hk.model,hk.api_key),('hkgai','hk','hk-key'))
    def test_plain_chat_and_json_are_distinct(self):
        client=DeepSeekClient('test-key')
        for method,structured in [(client.complete,False),(client.complete_json,True),(client.retry_truncated_json,True)]:
            with patch.object(client._opener,'open',return_value=response_for('hello')) as call:
                method([{'role':'user','content':'hello JSON'}])
                self.assertEqual('response_format' in json.loads(call.call_args.args[0].data),structured)
    def test_retry_uses_shared_exception(self):
        client=DeepSeekClient('test-key')
        self.assertIs(ModelResponseTruncated,HKGAIResponseTruncated)
        with patch.object(client._opener,'open',return_value=response_for('partial','length')):
            with self.assertRaises(ModelResponseTruncated):client.complete_json([])
    def test_chat_factory_selects_deepseek(self):
        with patch.object(chat,'load_settings',return_value=Settings(provider='deepseek',api_key='test-key')):
            self.assertIsInstance(chat._client(),DeepSeekClient)
