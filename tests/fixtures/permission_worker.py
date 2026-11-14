"""Real CLI/Graph/SQLite in separate processes, with deterministic model and HTTP."""
import json
from pathlib import Path
import socket
import sys
from unittest.mock import patch
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.agents.json_agent import JsonAgent
from src.application import runs
from src.cli.app import main
from src.config import Settings
from src.orchestration.models import ToolResult
from src.tools.web import _SafeRedirect

root = Path(sys.argv[1]); runs.PROJECT_ROOT = root
args = sys.argv[2:]
URL = 'https://docs.python.org/3/library/heapq.html'
plan = json.dumps({'subtasks': [
    {'id':'code','goal':'查资料并生成报告','capability':'coder','dependencies':[],
     'inputs':[],'outputs':['report.md'],'acceptance_criteria':['使用抓取结果或拒绝后的搜索摘要']},
    {'id':'verify','goal':'核对报告','capability':'verifier','dependencies':['code'],
     'inputs':['report.md'],'outputs':[],'acceptance_criteria':['结果真实']} ]})


def action(name, **arguments):
    return json.dumps({'name':name, 'arguments':arguments})


class Model:
    def complete(self, messages):
        system = messages[0]['content']
        if '被分配任务的Agent' in system: return action('accept_task')
        if 'subtasks' in system and '只返回JSON' in system: return plan
        if '独立文档Verifier' in system:
            return action('finish',passed=True,feedback='报告包含真实抓取结果或搜索摘要')
        previous = [json.loads(m['content']) for m in messages if m['role']=='assistant']
        if not previous: return action('web_search',query='Python heapq documentation')
        if len(previous)==1:
            url = 'http://127.0.0.1/private' if (root/'private_target').exists() else URL
            return action('fetch_url',url=url)
        if len(previous)==2:
            result=json.loads(messages[-1]['content'])['last_result']
            (root/'coder_observation.json').write_text(json.dumps(result))
            report=result['output'] if result['success'] else '搜索摘要：heapq 文档；拒绝或拦截原因：'+result['error']
            return action('write_file',path='report.md',content=report)
        return action('finish')


class Network:
    def __init__(self, **kwargs): pass
    def search(self, query, limit=5):
        with (root/'searches.txt').open('a') as stream: stream.write(query+'\n')
        return ToolResult(True,output='搜索摘要：heapq 文档')
    def fetch_url(self, url, max_chars=20000, *, approved_url=None):
        assert approved_url == url
        with (root/'fetches.txt').open('a') as stream: stream.write(url+'\n')
        if (root/'redirect').exists():
            target=(root/'redirect').read_text()
            try:
                _SafeRedirect(False, approved_url).redirect_request(Request(url),None,302,'',{},target)
            except ValueError as exc:
                return ToolResult(False,error=str(exc))
            with (root/'redirect_targets.txt').open('a') as stream: stream.write(target+'\n')
        return ToolResult(True,output='真实工具返回（可控网络）：'+url)


with patch.object(runs,'load_settings',return_value=Settings(provider='hkgai',api_key='test-only')), \
     patch.object(runs,'create_agent',side_effect=lambda *a:JsonAgent(Model())), \
     patch.object(runs,'WebTools',Network), \
     patch('socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('93.184.216.34',443))]):
    raise SystemExit(main(args))
