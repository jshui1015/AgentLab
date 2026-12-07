import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from src.hitl.service import ExecutionContext,HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action,Task
from src.orchestration.tool_loop import run_tool_loop
from src.orchestration.planning import short_plan
from src.tools.executor import ToolExecutor

class BatchReadTests(unittest.TestCase):
 def test_batched_reads_still_check_each_file_permission(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);work=root/'work';work.mkdir();(work/'a.txt').write_text('a');(work/'b.txt').write_text('b')
   human=HumanApprovalService(ApprovalStore(root/'approval.sqlite'))
   executor=ToolExecutor(work,human,allowed_tools={'read_file'})
   agent=Mock();agent.history=[];agent.next_action.return_value=Action('read_files',{'paths':json.dumps(['a.txt','b.txt'])})
   task=Task('read',work,input_files=('a.txt','b.txt'))
   result=run_tool_loop(task,agent,executor,ExecutionContext(task.id,'coder','read',1,allowed_tools=('read_file',)),max_steps=1)
   event=result['events'][0];self.assertEqual(event['status'],'SUCCEEDED');self.assertEqual(set(json.loads(event['result']['output'])),{'a.txt','b.txt'})
   denied=run_tool_loop(task,agent,executor,ExecutionContext(task.id,'coder','denied',1,allowed_tools=()),max_steps=1)
   self.assertEqual(denied['status'],'FAILED');self.assertIn('permission',denied['error'])
 def test_document_short_plan_requires_explicit_single_coder_constraints(self):
  task=Task('Summarize the given files in English',Path('/tmp'),input_files=('a.txt','b.txt'),output_files=('report.md',),planning={'scope':'single_coder'})
  self.assertIsNotNone(short_plan(task))
  with patch.dict('os.environ',{'AGENTLAB_DOC_SHORT_PLAN':'0'}):self.assertIsNone(short_plan(task))
  task.planning={'scope':'uncertain'};self.assertIsNone(short_plan(task))
  task.planning={'scope':'single_coder','required_roles':['researcher','coder','verifier']};self.assertIsNone(short_plan(task))


class BatchReadProtocolTests(unittest.TestCase):
 def test_native_array_and_legacy_string_use_same_canonical_action(self):
  from src.llm.actions import parse_action,ActionParseError
  native=parse_action(json.dumps({'name':'read_files','arguments':{'paths':['a.txt','b.txt']}}))
  legacy=parse_action(json.dumps({'name':'read_files','arguments':{'paths':json.dumps(['a.txt','b.txt'])}}))
  self.assertEqual(native,legacy)
  for value in [[],[1],[''],['a.txt']*9]:
   with self.assertRaises(ActionParseError):parse_action(json.dumps({'name':'read_files','arguments':{'paths':value}}))
  with self.assertRaises(ActionParseError):parse_action(json.dumps({'name':'write_file','arguments':{'path':['a.txt'],'content':'x'}}))

 def test_finish_rejects_existing_but_undeclared_asset_then_allows_repair(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);work=root/'work';work.mkdir()
   human=HumanApprovalService(ApprovalStore(root/'approval.sqlite'))
   executor=ToolExecutor(work,human,allowed_tools={'write_file','update_file'})
   agent=Mock();agent.history=[]
   agent.next_action.side_effect=[
    Action('write_file',{'path':'index.html','content':'<script src="/static/stray.js"></script>'}),
    Action('write_file',{'path':'static/app.js','content':'document.body.dataset.ready="1"'}),
    Action('write_file',{'path':'static/stray.js','content':'// not delivered'}),
    Action('finish',{}),
    Action('update_file',{'path':'index.html','content':'<script src="/static/app.js"></script>'}),
    Action('finish',{})]
   task=Task('Build a page',work,output_files=('index.html','static/app.js'),validator='agent')
   result=run_tool_loop(task,agent,executor,ExecutionContext(task.id,'coder','build',1),max_steps=7,planned_artifacts=task.output_files)
   self.assertEqual(result['status'],'SUCCEEDED',result)
   finishes=[e for e in result['events'] if e['action']=='finish']
   self.assertEqual([e['result']['success'] for e in finishes],[False,True])
   self.assertIn('stray.js',finishes[0]['result']['error'])
   self.assertIn('NOT be delivered',finishes[0]['result']['error'])
