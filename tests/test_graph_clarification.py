"""Cross-process CLI clarification with real Graph/checkpoint/HITL/tools."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

from src.application import runs
from src.application.human_requests import list_requests
from src.llm.actions import parse_action
from src.orchestration.checkpoints import CheckpointStore

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'tests/fixtures/graph_hitl_worker.py'


class ClarificationTests(unittest.TestCase):
    def test_parser_rejects_invalid_questions(self):
        for arguments in ({}, {'question':''}, {'question':'  '}, {'question':3}, {'question':'ok','extra':'x'}):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                parse_action(json.dumps({'name':'request_clarification','arguments':arguments}))
        self.assertEqual(parse_action('{"name":"request_clarification","arguments":{"question":"如何排序？"}}').name,
                         'request_clarification')

    def test_mismatched_request_binding_never_delivers_answer(self):
        from src.orchestration.models import Task, Action
        from src.orchestration.tool_loop import run_tool_loop
        from src.hitl.service import ExecutionContext
        from copy import deepcopy
        with tempfile.TemporaryDirectory() as folder:
            task = Task("sales", Path(folder), output_files=("report.md",), validator="agent")
            context = ExecutionContext("run", "coder", "code", 1)
            request = dict(id="request", kind="clarification", task_id="run", subtask_id="code",
                requesting_agent_id="coder", attempt=1, question="排序？", status="PENDING", response=None)
            executor, agent = Mock(), Mock()
            agent.history = []
            agent.next_action.return_value = Action("request_clarification", {"question":"排序？"})
            executor.human.request_clarification.return_value = request
            initial = run_tool_loop(task, agent, executor, context)
            self.assertEqual(initial["status"], "WAITING_HUMAN")
            for field, bad in (("kind","approval"),("task_id","other"),("subtask_id","other"),
                               ("requesting_agent_id","other"),("attempt",2),("question","different"),
                               ("status","REJECTED"),("response","")):
                executor.human.get_request.return_value = {**request, "status":"ANSWERED",
                    "response":"按名称",field:bad}
                agent.next_action.reset_mock()
                result = run_tool_loop(task, agent, executor, context,
                    continuation=deepcopy(initial["continuation"]))
                self.assertEqual(result["status"], "FAILED",field)
                agent.next_action.assert_not_called()
                executor.execute_action.assert_not_called()

    def test_process_exit_wait_answer_resume_without_replay(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(runs, 'PROJECT_ROOT', Path(folder)):
            root = Path(folder)
            (root/'clarification_mode').touch()
            (root/'tasks').mkdir()
            (root/'tasks/sales.txt').write_text('文具 7\n图书 7\n')
            (root/'tasks/sales.json').write_text(json.dumps({'name':'sales','goal':'统计并询问并列排序',
                'inputs':{'sales.txt':'sales.txt'},'outputs':['report.md'],'validator':'agent'}))
            def call(*args):
                result = subprocess.run([sys.executable,str(WORKER),str(root),'',*args],cwd=ROOT,
                    capture_output=True,text=True,encoding='utf-8',timeout=30)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                return result.stdout
            self.assertIn('WAITING_HUMAN',call('run','--task','tasks/sales.json'))
            workspace = next((root/'runs').iterdir())
            run_id = workspace.name
            request = list_requests(run_id)[0]
            store = CheckpointStore(workspace/'checkpoint.sqlite')
            before = store.load()['continuations']['code']
            self.assertEqual(before['step'],1)
            self.assertEqual(before['pending']['request_id'],request['id'])
            self.assertIn('WAITING_HUMAN',call('resume','--run-id',run_id))
            self.assertEqual(store.load()['continuations']['code'],before)
            self.assertEqual(list_requests(run_id)[0]['id'],request['id'])
            call('answer','--run-id',run_id,'--request-id',request['id'],'--text','销量相同时按品类名称排序')
            self.assertIn('SUCCEEDED',call('resume','--run-id',run_id))
            self.assertEqual((workspace/'report.md').read_text(),'图书 7\n文具 7\n')
            report=json.loads((workspace/'graph.json').read_text())
            events=report['results']['code']['execution']['events']
            self.assertEqual([e['action'] for e in events],['read_file','request_clarification','write_file','finish'])
            self.assertEqual(events[1]['result']['output'],'销量相同时按品类名称排序')
            self.assertEqual(runs.get_run_metrics(run_id)['node_execution_counts']['code'],1)
            prompt=(root/'last_coder_prompt.json').read_bytes()
            self.assertIn('SUCCEEDED',call('resume','--run-id',run_id))
            self.assertEqual((root/'last_coder_prompt.json').read_bytes(),prompt)
            self.assertEqual(len(list_requests(run_id,status=None)),1)
