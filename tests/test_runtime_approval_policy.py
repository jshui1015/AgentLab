import subprocess
import tempfile
import unittest
from pathlib import Path
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action
from src.tools.executor import ToolExecutor


class RuntimeApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.work=self.root/'work';self.work.mkdir()
        self.human=HumanApprovalService(ApprovalStore(self.root/'approval.sqlite'))
        self.executor=ToolExecutor(self.work,self.human)
        self.ctx=ExecutionContext('task','coder','code',1)
        self.file=self.work/'report.md';self.file.write_text('old')

    def decide(self, outcome, decision='approve'):
        self.human.decide_approval('task',outcome.request_id,decision)

    def test_file_mutations_reject_approve_once_and_stale_reapproval(self):
        for name in ('write_file','update_file','delete_file'):
            for mode in ('reject','approve','stale'):
                with self.subTest(name=name,mode=mode):
                    self.file.write_text('old')
                    args={'path':'report.md'}
                    if name!='delete_file': args['content']='new'
                    action=Action(name,args)
                    waiting=self.executor.execute_action(self.ctx,action)
                    self.assertEqual(waiting.status,'WAITING_APPROVAL')
                    self.assertEqual(self.file.read_text(),'old')
                    self.decide(waiting,'reject' if mode=='reject' else 'approve')
                    if mode=='stale': self.file.write_text('other')
                    result=self.executor.execute_action(self.ctx,action,waiting.request_id)
                    if mode=='reject':
                        self.assertEqual(result.status,'REJECTED');self.assertEqual(self.file.read_text(),'old')
                    elif mode=='stale':
                        self.assertEqual(result.status,'MISMATCH');self.assertEqual(self.file.read_text(),'other')
                        new=self.executor.request_approval(self.ctx,action)
                        self.assertNotEqual(new['id'],waiting.request_id)
                    else:
                        self.assertEqual(result.status,'SUCCEEDED')
                        if name=='delete_file': self.assertFalse(self.file.exists())
                        else: self.assertEqual(self.file.read_text(),'new')
                        repeat=self.executor.execute_action(self.ctx,action,waiting.request_id)
                        self.assertEqual(repeat.execution_id,result.execution_id)
                        self.assertEqual(repeat.status,'SUCCEEDED')

    def test_new_files_are_direct_but_readonly_and_escape_are_denied_before_approval(self):
        self.assertEqual(self.executor.execute_action(self.ctx,Action('write_file',{'path':'new.md','content':'new'})).status,'SUCCEEDED')
        protected=ToolExecutor(self.work,self.human,read_only_paths=(self.file,))
        for path in ('report.md','../outside.md'):
            out=protected.execute_action(self.ctx,Action('write_file',{'path':path,'content':'new'}))
            self.assertEqual(out.status,'FAILED')
        self.assertEqual(self.human.list_requests('task'),[])
        self.assertEqual(self.file.read_text(),'old')

    def git(self,*args):
        return subprocess.run(['git',*args],cwd=self.work,capture_output=True,text=True,check=True).stdout.strip()

    def init_git(self):
        self.git('init','--initial-branch=main')
        self.git('config','user.name','Test');self.git('config','user.email','test@example.com')

    def test_commit_rejection_does_not_stage_or_commit(self):
        self.init_git();before=self.git('status','--porcelain')
        action=Action('git_commit',{'message':'report','paths':'report.md'})
        waiting=self.executor.execute_action(self.ctx,action)
        self.assertEqual(waiting.status,'WAITING_APPROVAL')
        self.assertEqual(self.git('status','--porcelain'),before)
        self.decide(waiting,'reject')
        self.assertEqual(self.executor.execute_action(self.ctx,action,waiting.request_id).status,'REJECTED')
        self.assertEqual(self.git('status','--porcelain'),before)
        self.assertEqual(self.git('ls-files','--stage'),'')

    def test_commit_approved_executes_once_and_changed_target_requires_new_request(self):
        self.init_git();action=Action('git_commit',{'message':'report','paths':'report.md'})
        waiting=self.executor.execute_action(self.ctx,action);self.decide(waiting)
        self.file.write_text('changed')
        self.assertEqual(self.executor.execute_action(self.ctx,action,waiting.request_id).status,'MISMATCH')
        self.assertEqual(self.git('ls-files','--stage'),'')
        new=self.executor.request_approval(self.ctx,action);self.assertNotEqual(new['id'],waiting.request_id)
        self.human.decide_approval('task',new['id'],'approve')
        result=self.executor.execute_action(self.ctx,action,new['id']);self.assertEqual(result.status,'SUCCEEDED')
        head=self.git('rev-parse','HEAD')
        repeated=self.executor.execute_action(self.ctx,action,new['id'])
        self.assertEqual(repeated.execution_id,result.execution_id)
        self.assertEqual(self.git('rev-parse','HEAD'),head)
        self.assertEqual(self.git('rev-list','--count','HEAD'),'1')

    def test_missing_overwrite_target_requires_fresh_binding(self):
        action=Action('write_file',{'path':'report.md','content':'new'})
        waiting=self.executor.execute_action(self.ctx,action);self.decide(waiting)
        self.file.unlink()
        self.assertEqual(self.executor.execute_action(self.ctx,action,waiting.request_id).status,'MISMATCH')
        new=self.executor.request_approval(self.ctx,action)
        self.assertNotEqual(new['id'],waiting.request_id)
        self.human.decide_approval('task',new['id'],'approve')
        self.assertEqual(self.executor.execute_action(self.ctx,action,new['id']).status,'SUCCEEDED')

    def test_commit_symlink_and_ungranted_tool_denied_before_request(self):
        self.init_git()
        link=self.work/'alias.md'
        try:
            link.symlink_to(self.file)
        except OSError:
            self.skipTest('symlinks unavailable')
        action=Action('git_commit',{'message':'report','paths':'alias.md'})
        self.assertEqual(self.executor.execute_action(self.ctx,action).status,'FAILED')
        limited=ToolExecutor(self.work,self.human,allowed_tools=('read_file',))
        with self.assertRaises(ValueError):
            limited.request_approval(self.ctx,Action('write_file',{'path':'report.md','content':'new'}))
        self.assertEqual(self.human.list_requests('task'),[])

    def test_commit_mode_change_requires_new_approval(self):
        self.init_git()
        action=Action('git_commit',{'message':'report','paths':'report.md'})
        waiting=self.executor.execute_action(self.ctx,action);self.decide(waiting)
        before = self.file.stat().st_mode
        self.file.chmod(0o755)
        if self.file.stat().st_mode == before:
            self.skipTest("Filesystem does not represent executable mode changes")
        self.assertEqual(self.executor.execute_action(self.ctx,action,waiting.request_id).status,'MISMATCH')
        self.assertEqual(self.git('ls-files','--stage'),'')

    def test_commit_index_change_invalidates_approval(self):
        self.init_git();self.git('add','report.md')
        action=Action('git_commit',{'message':'staged report'})
        waiting=self.executor.execute_action(self.ctx,action);self.decide(waiting)
        self.git('reset')
        self.assertEqual(self.executor.execute_action(self.ctx,action,waiting.request_id).status,'FAILED')
