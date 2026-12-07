import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.hitl.service import HumanApprovalService,ExecutionContext
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action,ToolResult
from src.tools.executor import ToolExecutor

class Runner:
    calls=0
    def execution_config(self):
        return {'image':'sha256:'+'a'*64,'network':'none','root_readonly':True,'cap_drop':'ALL','no_new_privileges':True,'timeout':30}
    def run_snapshot(self,*args):
        Runner.calls+=1
        return ToolResult(True,output='test passed')

class AuthorizationTests(unittest.TestCase):
    def test_exact_test_reuses_authorization_but_actually_executes_again(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict('os.environ',{'AGENTLAB_PYTHON_APPROVAL':'risk'}):
            root=Path(folder);work=root/'one';work.mkdir()
            code='import os\nassert os.path.basename("/tmp/x") == "x"\n'
            (work/'test_app.py').write_text(code)
            human=HumanApprovalService(ApprovalStore(root/'approvals.sqlite'))
            Runner.calls=0
            runner=Runner();executor=ToolExecutor(work,human,runner=runner)
            action=Action('run_python',{'path':'test_app.py'})
            context=ExecutionContext('run','qa','first',1)
            wait=executor.execute_action(context,action)
            self.assertEqual(wait.status,'WAITING_APPROVAL')
            self.assertIn('Approval scope:',human.get_request('run',wait.request_id)['question'])
            human.decide_approval('run',wait.request_id,'approve')
            approved=executor.execute_action(context,action,wait.request_id)
            self.assertEqual(approved.status,'SUCCEEDED')
            other=root/'two';other.mkdir();(other/'test_app.py').write_text(code)
            second=ToolExecutor(other,human,runner=runner)
            result=second.execute_action(ExecutionContext('run','qa','second',2),action)
            self.assertEqual(result.status,'SUCCEEDED')
            self.assertEqual(result.authorization_reused_from,wait.request_id)
            self.assertEqual(runner.calls,2)
            (other/'test_app.py').write_text(code+'assert True\n')
            self.assertEqual(second.execute_action(ExecutionContext('run','qa','second',3),action).status,'WAITING_APPROVAL')
            different=ToolExecutor(work,human,runner=runner)
            self.assertEqual(different.execute_action(ExecutionContext('run','other-qa','third',1),action).status,'WAITING_APPROVAL')

    def test_permission_image_and_isolation_changes_invalidate_fingerprint(self):
        from src.hitl.test_authorization import fingerprint
        base={'identity':{'task_id':'r','agent_id':'qa','attempt':1},'entry':'test_x.py','reuse_scope':{'version':1,'allowed_tools':['run_python']},'manifest':[{'path':'test_x.py','sha256':'a'}],
            'sandbox':{'network':'none','root_readonly':True,'cap_drop':'ALL','no_new_privileges':True,'image':'old'},'writable_outputs':[],'output_state':{}}
        self.assertIsNotNone(fingerprint(base))
        for change in ({'sandbox':base['sandbox']|{'image':'new'}},{'reuse_scope':{'version':1,'allowed_tools':['run_python','write_file']}},{'entry':'test_other.py'}):
            self.assertNotEqual(fingerprint(base),fingerprint(base|change))
        self.assertIsNone(fingerprint(base|{'sandbox':base['sandbox']|{'network':'bridge'}}))
        self.assertIsNone(fingerprint(base|{'reuse_scope':None}))

class RealDockerAuthorizationTests(unittest.TestCase):
    @unittest.skipUnless(__import__('os').environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Opt-in real Docker authorization integration')
    def test_repeat_is_executed_and_audited_not_cached(self):
        import sqlite3
        from src.sandbox.runner import DockerRunner
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'AGENTLAB_PYTHON_APPROVAL':'risk'}):
            work=Path(folder)/'work';work.mkdir();(work/'test_scope.py').write_text('module=__import__("math")\nprint(module.sqrt(4))\n')
            human=HumanApprovalService(ApprovalStore(Path(folder)/'approval.sqlite'))
            executor=ToolExecutor(work,human,runner=DockerRunner())
            action=Action('run_python',{'path':'test_scope.py'});context=ExecutionContext('scope-real','qa','first',1)
            wait=executor.execute_action(context,action)
            self.assertEqual(wait.status,'WAITING_APPROVAL',wait)
            human.decide_approval('scope-real',wait.request_id,'approve')
            first=executor.execute_action(context,action,wait.request_id)
            self.assertEqual(first.status,'SUCCEEDED',first)
            second=executor.execute_action(ExecutionContext('scope-real','qa','second',2),action)
            self.assertEqual(second.status,'SUCCEEDED',second)
            self.assertEqual(second.authorization_reused_from,wait.request_id)
            self.assertNotEqual(first.execution_id,second.execution_id)
            from contextlib import closing
            with closing(sqlite3.connect(Path(folder)/'approval.sqlite')) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM authorization_reuse').fetchone()[0],1)
