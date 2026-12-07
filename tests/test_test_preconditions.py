import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from src.evaluation.test_preconditions import analyze,inspect,PREFIX,unresolved
from src.tools.files import FileTools
from src.tools.executor import ToolExecutor,ExecutionOutcome
from src.hitl.service import ExecutionContext,HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Task,Action,ToolResult
from src.agents.json_agent import JsonAgent
from src.llm.scripted import ScriptedClient
from src.orchestration.tool_loop import run_tool_loop

BAD="""import unittest
class Suite(unittest.TestCase):
 def book(self, room):
  return self.client.post('/book',json={'room':room})
 def test_count(self):
  self.book('A')
  self.book('A')
  self.assertEqual(self.client.get('/count').get_json()['count'],2)
"""
GOOD="""import unittest
class Suite(unittest.TestCase):
 def book(self, room):
  response=self.client.post('/book',json={'room':room})
  self.assertEqual(response.status_code,201)
  return response
 def test_count(self):
  self.book('A')
  self.book('B')
  self.assertEqual(self.client.get('/count').get_json()['count'],2)
"""
class PreconditionsTests(unittest.TestCase):
 def test_discarded_fixture_results_are_detected_without_business_names(self):
  issues=analyze(BAD,'test_any.py');self.assertEqual(len(issues),2)
  self.assertTrue(all(i['source_sha256'] and i['line'] for i in issues))
  self.assertEqual(analyze(GOOD),[])
 def test_negative_case_retains_its_explicit_rejection_assertion(self):
  source=BAD.replace("  self.book('A')\n  self.book('A')", "  rejected=self.book('A')\n  self.assertEqual(rejected.status_code,409)")
  self.assertEqual(analyze(source),[])
 def test_unrelated_assertion_does_not_prove_request_success(self):
  source=GOOD.replace('self.assertEqual(response.status_code,201)','self.assertEqual(len([]),0)')
  self.assertTrue(analyze(source))
 def test_cli_ignored_return_requires_check(self):
  self.assertTrue(analyze('import subprocess\ndef test_case():\n subprocess.run(["python","app.py"])'))
  self.assertEqual(analyze('import subprocess\ndef test_case():\n subprocess.run(["python","app.py"],check=True)'),[])
 def test_imported_tests_checked_unused_history_ignored(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'tests').mkdir();(root/'previous').mkdir()
   (root/'test_entry.py').write_text('from tests import test_case')
   (root/'tests/test_case.py').write_text(BAD);(root/'previous/test_old.py').write_text(BAD)
   issues=inspect(FileTools(root),'test_entry.py');self.assertEqual({i['file'] for i in issues},{'tests/test_case.py'})
 def test_bad_test_does_not_launch_or_request_execution_approval(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);work=root/'work';work.mkdir();(work/'test_case.py').write_text(BAD)
   human=HumanApprovalService(ApprovalStore(root/'approval.sqlite'));runner=Mock();executor=ToolExecutor(work,human,runner=runner)
   outcome=executor.execute_action(ExecutionContext('run','qa','test',1),Action('run_python',{'path':'test_case.py'}))
   self.assertEqual(outcome.status,'REVISE_TEST');self.assertTrue(outcome.result.error.startswith(PREFIX));runner.run_snapshot.assert_not_called();self.assertEqual(human.list_requests('run'),[])
 def test_unresolved_fixture_blocks_upstream_report(self):
  with tempfile.TemporaryDirectory() as folder:
   agent=JsonAgent(ScriptedClient([json.dumps({'name':'run_python','arguments':{'path':'test_case.py'}}),json.dumps({'name':'report_defect','arguments':{'path':'app.py','command':'count','expected':'2','actual':'1'}})]))
   executor=Mock();executor.execute_action.return_value=ExecutionOutcome(None,'REVISE_TEST',ToolResult(False,error=PREFIX+'setup unchecked'))
   result=run_tool_loop(Task('test',Path(folder),input_files=('app.py',)),agent,executor,ExecutionContext('run','qa','tests',1,('run_python',)),max_steps=2,allow_defect_reports=True)
   self.assertNotIn('defect_report',result);self.assertEqual(result['events'][-1]['status'],'TEST_PRECONDITION_UNVERIFIED')
 def test_real_failure_after_valid_preconditions_can_still_report_upstream(self):
  with tempfile.TemporaryDirectory() as folder:
   agent=JsonAgent(ScriptedClient([json.dumps({'name':'run_python','arguments':{'path':'test_case.py'}}),json.dumps({'name':'report_defect','arguments':{'path':'app.py','command':'count','expected':'2','actual':'0'}})]))
   executor=Mock();executor.execute_action.return_value=ExecutionOutcome('executed','FAILED',ToolResult(False,error='AssertionError: 0 != 2'))
   result=run_tool_loop(Task('test',Path(folder),input_files=('app.py',)),agent,executor,ExecutionContext('run','qa','tests',1,('run_python',)),max_steps=2,allow_defect_reports=True)
   self.assertEqual(result['defect_report']['defects'][0]['files'],['app.py'])
 def test_cli_aliases_and_from_import_are_checked(self):
  for header,call in [('import subprocess as sp','sp.run'),('from subprocess import run as execute','execute')]:
   self.assertTrue(analyze(header+'\n'+'def test_case():\n '+call+'(["python","app.py"])'))
 def test_unrelated_test_cannot_clear_fixture_error(self):
  events=[{'action':'run_python','arguments':{'path':'test_bad.py'},'result':{'error':PREFIX+'unchecked'}},{'action':'run_python','arguments':{'path':'test_other.py'},'result':{'success':True}}]
  self.assertIsNotNone(unresolved(events));events.append({'action':'run_python','arguments':{'path':'test_bad.py'},'result':{'success':True}});self.assertIsNone(unresolved(events))

APP="""from flask import Flask,request,jsonify
app=Flask(__name__);bookings=[]
@app.post('/book')
def book():
 room=request.get_json()['room']
 if room in bookings:return jsonify(error='conflict'),409
 bookings.append(room);return jsonify(id=len(bookings)),201
@app.get('/count')
def count():return jsonify(count=len(bookings))
"""
@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Opt-in real offline Docker precondition integration')
class PreconditionsDockerTests(unittest.TestCase):
 evidence={}
 def test_correct_fixture_passes_genuine_business_bug_still_fails(self):
  from src.sandbox.runner import DockerRunner
  for case,app,expected in [('correct',APP,True),('genuine_bug',APP.replace('count=len(bookings)','count=0'),False)]:
   with self.subTest(case=case),tempfile.TemporaryDirectory() as folder:
    root=Path(folder);work=root/'work';work.mkdir();(work/'app.py').write_text(app)
    suite=GOOD.replace(' def test_count(self):'," def setUp(self):\n  from app import app,bookings\n  bookings.clear();self.client=app.test_client()\n def test_count(self):")
    (work/'test_case.py').write_text(suite+'\nif __name__=="__main__":unittest.main()\n')
    human=HumanApprovalService(ApprovalStore(root/'approval.sqlite'));executor=ToolExecutor(work,human,runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1'))
    context=ExecutionContext('run','qa','tests',1);action=Action('run_python',{'path':'test_case.py'});result=executor.execute_action(context,action)
    if result.status=='WAITING_APPROVAL':
     human.decide_approval('run',result.request_id,'approve');result=executor.execute_action(context,action,result.request_id)
    self.evidence[case]={'status':result.status,'success':result.result.success,'output':result.result.output,'error':result.result.error}
    self.assertEqual(result.result.success,expected,result)
    if not expected:self.assertIn('AssertionError',result.result.error+result.result.output)
