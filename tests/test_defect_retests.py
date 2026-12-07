import json,tempfile,unittest
from pathlib import Path
from collections import Counter
from src.evaluation.defect_retests import targets,next_entry
from src.evaluation.verifier import verify_with_agent
from src.orchestration.defect_ledger import update
from src.orchestration.models import Task,ToolResult,AgentProfile
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler

DEFECT={'command':"pytest.main(['test_app.py']) then query the application",'expected':'suite passes and does not leak data','actual':'shared DB pollution','files':['test_app.py']}

class Runner:
 def __init__(self,fail=False):self.paths=[];self.fail=fail
 def execution_config(self):return {'image':'fake-image','network':'none','timeout':30}
 def run_snapshot(self,workspace,path,output_root,outputs):
  self.paths.append(path)
  return ToolResult(not(self.fail and path=='test_app.py'),output='Ran 1 test\nOK\n' if not self.fail else 'test result',error='real failure' if self.fail and path=='test_app.py' else '')

class Client:
 def __init__(self,actions):self.actions=iter(actions);self.calls=0;self.messages=None
 def complete(self,messages):
  self.calls+=1;self.messages=messages;return json.dumps(next(self.actions))

def action(name,**kwargs):return {'name':name,'arguments':kwargs}

class DefectRetestTests(unittest.TestCase):
 def ledger(self):
  ledger={};update(ledger,'qa',{'success':False,'defects':[DEFECT]},1);return ledger
 def test_only_uniquely_declared_test_paths_are_selected_never_commands(self):
  d={'id':'d','command':'python test_app.py; rm -rf /; python app.py','files':['app.py','../test_other.py']}
  self.assertEqual(targets([d],('app.py','tests/test_app.py')),{'tests/test_app.py':['d']})
  self.assertEqual(targets([d],('a/test_app.py','b/test_app.py')),{});self.assertEqual(targets([d],('app.py',)),{})
 def test_eight_entry_budget_is_enforced(self):
  files=[f'test_{i}.py' for i in range(9)]
  with self.assertRaisesRegex(ValueError,'budget'):targets([{'id':'d','command':' '.join(files),'files':files}],files)
 def run_case(self,actions,fail=False):
  self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup);root=Path(self.folder.name)
  (root/'app.py').write_text('VALUE=1')
  (root/'test_app.py').write_text('import unittest\nclass Tests(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\nif __name__=="__main__": unittest.main()')
  ledger=self.ledger();runner=Runner(fail);client=Client(actions)
  result=verify_with_agent(Task('Build web app',root,output_files=('app.py','test_app.py')),client,evidence={'unresolved_defects':list(ledger.values())},runner=runner,max_steps=10)
  return result,ledger,runner,client
 def independent_actions(self):
  return [action('write_file',path='verification_tests/test_result.py',content='import unittest\nclass QA(unittest.TestCase):\n def test_independent(self): self.assertEqual(1,1)\nif __name__=="__main__":unittest.main()'),action('run_python',path='verification_tests/test_result.py'),action('finish',passed=True,feedback='Independent reproduction passed')]
 def test_runtime_replays_twice_then_requires_independent_qa_and_links_defect(self):
  result,ledger,runner,client=self.run_case(self.independent_actions())
  self.assertTrue(result['success'],result);self.assertEqual(runner.paths,['test_app.py','test_app.py','verification_tests/test_result.py']);self.assertEqual(client.calls,3)
  runs=[e for e in result['verification_events'] if e.get('origin')=='runtime_defect_retest'];self.assertEqual(len(runs),2)
  self.assertTrue(all(e['defect_ids']==list(ledger) and len(e['source_sha256'])==64 for e in runs))
  self.assertEqual(len({e['execution_id'] for e in runs}),2)
  update(ledger,'qa',result,2);item=next(iter(ledger.values()));self.assertEqual(item['status'],'RESOLVED');self.assertEqual(len(item['retest']['retest_runs']),2)
 def test_early_finish_cannot_replace_independent_qa(self):
  result,ledger,runner,client=self.run_case([action('finish',passed=True,feedback='Suite passed'),*self.independent_actions()])
  self.assertTrue(result['success'],result);self.assertTrue(any('separate independent QA' in e.get('error','') for e in result['verification_events']))
 def test_failed_delivered_retest_is_not_repeated_or_erased(self):
  result,ledger,runner,client=self.run_case([action('finish',passed=False,feedback='Retest still fails',defects=[DEFECT])],True)
  self.assertFalse(result['success']);self.assertEqual(runner.paths,['test_app.py']);update(ledger,'qa',result,2);self.assertEqual(next(iter(ledger.values()))['status'],'OPEN')
 def test_unrelated_pass_cannot_close_named_suite(self):
  ledger=self.ledger();update(ledger,'qa',{'success':True,'verification_events':[{'action':'run_python','arguments':{'path':'verification_tests/test_other.py'},'result':{'success':True}}]},2)
  self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
 def test_scheduler_delivers_runtime_ledger_to_custom_verifier_role(self):
  registry=AgentRegistry();registry.register(AgentProfile('custom_builder','coder',('build',)));registry.register(AgentProfile('custom_checker','verifier',('check',)))
  rows=[dict(id='build',goal='build',capability='build',dependencies=[],inputs=[],outputs=['test_app.py'],acceptance_criteria=['works']),dict(id='review',goal='review',capability='check',dependencies=['build'],inputs=['test_app.py'],outputs=[],acceptance_criteria=['works'])]
  calls=Counter()
  def handler(node,inputs):
   calls[node.id]+=1
   if node.id=='build':return {'success':True,'artifacts':{'test_app.py':'test'}}
   if calls[node.id]==1:return {'success':False,'revision_required':True,'feedback':'repair isolation','defects':[DEFECT]}
   pending=inputs['__unresolved_defects__'];self.assertEqual(len(pending),1);self.assertEqual(pending[0]['files'],['test_app.py']);self.assertEqual(pending[0]['status'],'AWAITING_RETEST')
   return {'success':True,'verification_events':[{'action':'run_python','arguments':{'path':'test_app.py'},'result':{'success':True}}]}
  result=GraphScheduler(registry,{'custom_builder':handler,'custom_checker':handler},max_revisions=1,skip_negotiation=True).run(json.dumps({'subtasks':rows}),'r',metadata={'track_defects':True})
  self.assertEqual(result['status'],'SUCCEEDED',result);self.assertEqual(next(iter(result['defect_ledger'].values()))['status'],'RESOLVED')

class RetestIdempotencyTests(unittest.TestCase):
 def test_each_repeat_is_fresh_but_resume_is_idempotent(self):
  from src.tools.executor import ToolExecutor,ExecutionContext
  from src.hitl.service import HumanApprovalService
  from src.hitl.store import ApprovalStore
  from src.orchestration.models import Action
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);work=root/'work';work.mkdir();(work/'test_app.py').write_text('assert True');(work/'app.py').write_text('print(1)')
   runner=Runner();executor=ToolExecutor(work,HumanApprovalService(ApprovalStore(root/'requests.sqlite')),runner=runner)
   context=ExecutionContext('r','qa','review',2);action=Action('run_python',{'path':'test_app.py'})
   a=executor.execute_action(context,action,retest_sequence=1);b=executor.execute_action(context,action,retest_sequence=2);resumed=executor.execute_action(context,action,retest_sequence=2)
   self.assertEqual(runner.paths,['test_app.py','test_app.py']);self.assertNotEqual(a.execution_id,b.execution_id);self.assertEqual(b.execution_id,resumed.execution_id)
   for bad in [0,3,True]:self.assertFalse(executor.execute_action(context,action,retest_sequence=bad).result.success)
   self.assertFalse(executor.execute_action(context,Action('run_python',{'path':'app.py'}),retest_sequence=1).result.success)

 def test_explicit_approval_does_not_collapse_distinct_repeats_or_allow_wrong_actor(self):
  from src.tools.executor import ToolExecutor,ExecutionContext
  from src.hitl.service import HumanApprovalService
  from src.hitl.store import ApprovalStore
  from src.orchestration.models import Action
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);work=root/'work';work.mkdir();(work/'test_app.py').write_text('import statistics\nassert statistics.mean([1,3])==2')
   runner=Runner();runner.execution_config=lambda: {'image':'fake-image','network':'none','timeout':30,'root_readonly':True,'cap_drop':'ALL','no_new_privileges':True};human=HumanApprovalService(ApprovalStore(root/'requests.sqlite'));executor=ToolExecutor(work,human,runner=runner)
   context=ExecutionContext('r','qa','review',2);action=Action('run_python',{'path':'test_app.py'})
   pending=executor.execute_action(context,action,retest_sequence=1);self.assertEqual(pending.status,'WAITING_APPROVAL');request={'id':pending.request_id};human.decide_approval('r',request['id'],'approve')
   a=executor.execute_action(context,action,request['id'],retest_sequence=1);b=executor.execute_action(context,action,retest_sequence=2);resumed=executor.execute_action(context,action,retest_sequence=2)
   self.assertTrue(a.result.success,a);self.assertTrue(b.result.success,b);self.assertEqual(b.authorization_reused_from,request['id']);self.assertNotEqual(a.execution_id,b.execution_id);self.assertEqual(b.execution_id,resumed.execution_id);self.assertEqual(runner.paths,['test_app.py','test_app.py'])
   misused=executor.execute_action(context,action,request['id'],retest_sequence=2);self.assertFalse(misused.result.success)
   wrong=executor.execute_action(ExecutionContext('r','other','review',2),action,request['id'],retest_sequence=2)
   self.assertFalse(wrong.result.success);self.assertEqual(runner.paths,['test_app.py','test_app.py'])

 def test_nonreusable_single_approval_requires_a_fresh_decision_for_repeat_two(self):
  from src.tools.executor import ToolExecutor,ExecutionContext
  from src.hitl.service import HumanApprovalService
  from src.hitl.store import ApprovalStore
  from src.orchestration.models import Action
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);work=root/'work';work.mkdir();(work/'test_app.py').write_text('import statistics\nassert statistics.mean([1,3])==2')
   runner=Runner();human=HumanApprovalService(ApprovalStore(root/'requests.sqlite'));executor=ToolExecutor(work,human,runner=runner);context=ExecutionContext('r','qa','review',2);action=Action('run_python',{'path':'test_app.py'})
   first=executor.execute_action(context,action,retest_sequence=1);self.assertEqual(first.status,'WAITING_APPROVAL');human.decide_approval('r',first.request_id,'approve');a=executor.execute_action(context,action,first.request_id,retest_sequence=1)
   second=executor.execute_action(context,action,retest_sequence=2);self.assertEqual(second.status,'WAITING_APPROVAL');self.assertNotEqual(first.request_id,second.request_id);self.assertEqual(runner.paths,['test_app.py'])
   human.decide_approval('r',second.request_id,'approve');b=executor.execute_action(context,action,second.request_id,retest_sequence=2);self.assertTrue(b.result.success,b);self.assertNotEqual(a.execution_id,b.execution_id);self.assertEqual(runner.paths,['test_app.py','test_app.py'])
 def test_duplicate_execution_ids_do_not_satisfy_two_fresh_runs(self):
  event={'origin':'runtime_defect_retest','execution_id':'same','arguments':{'path':'test_app.py'},'result':{'success':True}}
  self.assertEqual(next_entry({'test_app.py':['d']},[event,event]),'test_app.py')
