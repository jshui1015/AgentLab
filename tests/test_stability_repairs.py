import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.evaluation.test_preconditions import analyze,inspect
from src.tools.files import FileTools
from src.agents.json_agent import JsonAgent
from src.llm.scripted import ScriptedClient
from src.orchestration.models import Task,Action
from src.llm.actions import ActionParseError
from src.evaluation.browser_contract import required,validate

class RepairRulesTests(unittest.TestCase):
 def test_extended_windows_path_is_a_valid_sqlite_uri(self):
  from pathlib import PureWindowsPath
  from src.memory.store import _database_uri
  self.assertEqual(_database_uri(PureWindowsPath(r"\\?\C:\Users\test\memory.sqlite")),'file:///C:/Users/test/memory.sqlite')
 def test_function_testcase_rejects_pytest_fixtures_but_allows_plain_function(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_app.py').write_text('import pytest\n@pytest.fixture()\ndef client(): return 1\ndef test_value(client): assert client==1')
   (root/'test_qa.py').write_text('import unittest\nimport test_app as delivered\nunittest.FunctionTestCase(delivered.test_value)')
   self.assertTrue(any('pytest' in row['rule'] for row in inspect(FileTools(root),'test_qa.py')))
  self.assertEqual(analyze('import unittest\ndef check(): assert True\nunittest.FunctionTestCase(check)'),[])
 def test_thread_clients_require_separate_instances(self):
  shared="""import threading
from app import app
client=app.test_client()
def worker(): client.get('/')
t=threading.Thread(target=worker)
"""
  self.assertTrue(any('concurrent_workers' in r['rule'] for r in analyze(shared)))
  good=shared.replace("client=app.test_client()\ndef worker(): client.get('/')", "def worker():\n client=app.test_client()\n client.get('/')")
  self.assertFalse(analyze(good))
 def test_protocol_response_saved_with_field_type_and_redacted_key(self):
  with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'LLM_API_KEY':'sk-test-private-key123'}):
   agent=JsonAgent(ScriptedClient([json.dumps({'name':'write_file','arguments':{'path':['bad'],'content':'sk-test-private-key123'}})]),max_format_retries=0)
   agent.diagnostics_dir=Path(folder)
   with self.assertRaises(ActionParseError):agent.next_action(Task('test',Path(folder)),None)
   record=json.loads(next(Path(folder).glob('*.json')).read_text(encoding='utf-8'))
   self.assertIn('arguments.path',record['error']);self.assertNotIn('sk-test-private-key123',record['response'])
   self.assertEqual(record['invalid_fields'][0]['type'],'list')
 def test_dashboard_contract_requires_numeric_interaction_evidence(self):
  task=Task('Build an interactive dashboard',Path('.'))
  self.assertTrue(required(task,{'templates/dashboard.html':'x'}))
  self.assertTrue(required(Task('Show the uploaded sales',Path('.')),{'index.html':'<div class="kpi">0</div>'}))
  self.assertFalse(required(Task('Write a page',Path('.')),{'index.html':'<h1>About charts</h1>'}))
  config={'entry':'app.py','framework':'flask','steps':[{'action':'assert_text','selector':'body','value':'Dashboard'}]}
  with self.assertRaises(ValueError):validate(config,['app.py'],data_required=True)
  config['steps']=[{'action':'capture','selector':'#chart','name':'old'},{'action':'assert_number','selector':'#kpi','value':1},{'action':'click','selector':'button'},{'action':'assert_number','selector':'#kpi','value':2},{'action':'assert_changed','selector':'#chart','name':'old'}]
  config['steps'][0:0]=[{'action':'api_request','selector':'body','url':'/records','method':'POST'},{'action':'reload','selector':'body'}]
  validate(config,['app.py'],data_required=True)

@unittest.skipUnless(os.getenv('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Real offline Docker')
class TrustedRunnerDockerTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  # The cache tag depends on the local base image digest and CPU architecture.
  from src.sandbox.dependencies import prepare_image
  from src.sandbox.runner import BASE_IMAGE
  cls.image = prepare_image(BASE_IMAGE, {"runtime": ["flask"], "test": ["pytest"]})

 def execute(self,source,extra=None):
  from src.sandbox.runner import DockerRunner
  from src.tools.executor import ToolExecutor,ExecutionContext
  from src.hitl.service import HumanApprovalService
  from src.hitl.store import ApprovalStore
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder).resolve();work=root/'work';work.mkdir();(work/'test_case.py').write_text(source)
   for name,text in (extra or {}).items():(work/name).write_text(text)
   human=HumanApprovalService(ApprovalStore(root/'requests.sqlite'));executor=ToolExecutor(work,human,runner=DockerRunner(image=self.image))
   ctx=ExecutionContext('r','qa','test',1);action=Action('run_python',{'path':'test_case.py'})
   result=executor.execute_action(ctx,action);needed=result.status=='WAITING_APPROVAL'
   if needed:
    human.decide_approval('r',result.request_id,'approve');result=executor.execute_action(ctx,action,result.request_id)
   return result,needed
 def test_approved_pytest_actually_collects_fixtures(self):
  source='import statistics,pytest\n@pytest.fixture()\ndef sample(): return [1,3]\ndef test_mean(sample): assert statistics.mean(sample)==2'
  result,approved=self.execute(source);self.assertTrue(approved);self.assertTrue(result.result.success,result);self.assertIn('1 passed',result.result.output)
 def test_approved_pytest_failure_not_zero_exit(self):
  result,approved=self.execute('import statistics,pytest\ndef test_bad(): assert False')
  self.assertTrue(approved);self.assertFalse(result.result.success);self.assertIn('1 failed',result.result.output)
 def test_approved_empty_pytest_fails(self):
  result,approved=self.execute('import statistics,pytest')
  self.assertTrue(approved);self.assertFalse(result.result.success);self.assertIn('ZERO_TESTS_COLLECTED',result.result.error)
 def test_new_application_env_names_are_scoped(self):
  for key in ['BOOKING_DB_PATH','AGENTLAB_DATA_DIR']:
   source="import os,tempfile,sqlite3\nwith tempfile.TemporaryDirectory() as d:\n os.environ["+repr(key)+"]=d\n c=sqlite3.connect(d+'/test.db')\n c.execute('create table x(id integer)')\n c.close()\n assert os.environ["+repr(key)+"]==d"
   result,approved=self.execute(source);self.assertFalse(approved);self.assertTrue(result.result.success,result)
 def test_env_cannot_authorize_host_path(self):
  result,approved=self.execute("import os\nos.environ['BOOKING_DB_PATH']='/etc/escape.db'")
  self.assertFalse(approved);self.assertFalse(result.result.success);self.assertIn('private /tmp',result.result.error)

 def test_caught_cross_thread_client_violation_still_fails(self):
  source="""import threading
from flask import Flask
app=Flask(__name__)
shared=app.test_client()
alias=shared
errors=[]
def worker():
 try: alias.get('/')
 except RuntimeError as error: errors.append(str(error))
t=threading.Thread(target=worker)
t.start();t.join()
assert errors
"""
  result,approved=self.execute(source)
  self.assertFalse(approved);self.assertFalse(result.result.success);self.assertIn('CONCURRENT_CLIENT_SHARED',result.result.error)
 def test_client_created_inside_worker_passes(self):
  source="""import threading
from flask import Flask
app=Flask(__name__)
results=[]
def worker():
 client=app.test_client()
 results.append(client.get('/').status_code)
t=threading.Thread(target=worker)
t.start();t.join()
assert results==[404]
"""
  result,approved=self.execute(source)
  self.assertFalse(approved);self.assertTrue(result.result.success,result)

 def test_approved_explicit_pytest_wrapper_passes(self):
  source="import statistics,pytest\nraise SystemExit(pytest.main(['test_inner.py']))"
  result,approved=self.execute(source,extra={'test_inner.py':'def test_value(): assert 2+2==4'})
  self.assertTrue(approved);self.assertTrue(result.result.success,result);self.assertIn('1 passed',result.result.output)
 def test_approved_inherited_unittest_without_main_is_collected(self):
  source='import statistics\nfrom checks import Base\nclass Tests(Base): pass'
  extra={'checks.py':'import unittest\nclass Base(unittest.TestCase):\n def test_value(self): self.assertEqual(2+2,4)'}
  result,approved=self.execute(source,extra=extra)
  self.assertTrue(approved);self.assertTrue(result.result.success,result);self.assertIn('Ran 2 tests',result.result.output+result.result.error)
