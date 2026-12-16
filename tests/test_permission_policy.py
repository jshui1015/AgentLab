"""One-action permission scope, denial, replay and process recovery."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.application import runs
from src.application.human_requests import list_requests
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import Action, ToolResult
from src.tools.executor import ToolExecutor
from src.tools.permission_policy import validate_permission_policy
from src.tools.web import WebTools, _SafeRedirect, _public_connection
from urllib.request import Request

PROJECT=Path(__file__).resolve().parents[1]
URL='https://docs.python.org/3/library/heapq.html'
POLICY={'fetch_url':{'requestable_domains':['docs.python.org'],'reason':'核对官方文档，网页正文逐次批准'}}
DNS=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('93.184.216.34',443))]


class PermissionPolicyTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.work=self.root/'work';self.work.mkdir()
        self.human=HumanApprovalService(ApprovalStore(self.root/'approval.sqlite'))
        self.web=Mock();self.web.fetch_url.return_value=ToolResult(True,output='page')
        self.context=ExecutionContext('task','coder','code',1,('web_search',))
        self.executor=self.executor_for()
        dns=patch('socket.getaddrinfo',return_value=DNS);dns.start();self.addCleanup(dns.stop)

    def executor_for(self, **options):
        return ToolExecutor(self.work,self.human,web=self.web,allowed_tools=('web_search',),
            permission_policy=options.pop('permission_policy',POLICY),permission_task_id='task',**options)

    def request(self, url=URL):
        action=Action('fetch_url',{'url':url})
        waiting=self.executor.execute_action(self.context,action)
        self.assertEqual(waiting.status,'WAITING_APPROVAL')
        return action,waiting

    def test_scope_replay_and_no_long_term_grant(self):
        action,waiting=self.request()
        record=self.human.get_request('task',waiting.request_id)
        scope=json.loads(record['action']['permission_binding'])
        self.assertEqual(scope['parameters'],{'url':URL,'max_chars':20000})
        self.assertEqual(scope['attempt'],1);self.assertEqual(scope['uses'],1)
        self.human.decide_approval('task',waiting.request_id,'approve')
        result=self.executor.execute_action(self.context,action,waiting.request_id)
        self.assertEqual(result.status,'SUCCEEDED')
        self.assertEqual(self.executor.execute_action(self.context,action,waiting.request_id).execution_id,result.execution_id)
        self.web.fetch_url.assert_called_once_with(URL,20000,approved_url=URL)
        self.assertNotIn('fetch_url',self.context.allowed_tools)
        self.assertNotIn('fetch_url',self.executor.allowed_tools)
        fresh=self.executor.execute_action(self.context,action)
        self.assertEqual(fresh.status,'WAITING_APPROVAL');self.assertNotEqual(fresh.request_id,waiting.request_id)

    def test_parameter_identity_phase_and_target_changes_require_new_request(self):
        action,waiting=self.request();self.human.decide_approval('task',waiting.request_id,'approve')
        cases=[(self.context,Action('fetch_url',{'url':URL+'?v=2'})),
               (self.context,Action('fetch_url',{'url':URL,'max_chars':'1000'})),
               (ExecutionContext('task','coder','other',1,()),action),
               (ExecutionContext('task','coder','code',2,()),action)]
        for context,changed in cases:
            with self.subTest(context=context,action=changed):
                self.assertEqual(self.executor.execute_action(context,changed,waiting.request_id).status,'MISMATCH')
                request=self.executor.request_approval(context,changed)
                self.assertNotEqual(request['id'],waiting.request_id)
        forbidden=self.executor_for(execution_phase='final_verifier')
        self.assertEqual(forbidden.execute_action(self.context,action,waiting.request_id).status,'FAILED')
        self.web.fetch_url.assert_not_called()

    def test_reject_revocation_and_unknown(self):
        action,waiting=self.request();self.human.decide_approval('task',waiting.request_id,'reject','使用搜索摘要')
        rejected=self.executor.execute_action(self.context,action,waiting.request_id)
        self.assertEqual(rejected.status,'REJECTED');self.assertIn('使用搜索摘要',rejected.result.error)
        self.assertEqual(self.executor_for(permission_policy={}).execute_action(self.context,action,waiting.request_id).status,'FAILED')
        action,waiting=self.request(URL+'?new=1');self.human.decide_approval('task',waiting.request_id,'approve')
        stored=self.human.get_request('task',waiting.request_id)
        self.human.begin_execution(self.context,Action('fetch_url',stored['action']),request_id=waiting.request_id)
        self.assertEqual(self.executor.execute_action(self.context,action,waiting.request_id).status,'UNKNOWN')
        self.assertEqual(self.executor.execute_action(self.context,action,waiting.request_id).status,'UNKNOWN')
        self.web.fetch_url.assert_not_called()

    def test_forbidden_targets_and_roles_do_not_create_requests(self):
        for url in ('http://127.0.0.1/', 'http://169.254.169.254/', 'https://evil.example/a',
                    'https://docs.python.org.evil.example/', 'https://user:pass@docs.python.org/',
                    'https://docs.python.org:444/', 'file:///etc/passwd'):
            with self.subTest(url=url):
                action=Action('fetch_url',{'url':url})
                self.assertEqual(self.executor.execute_action(self.context,action).status,'FAILED')
                with self.assertRaises(ValueError):self.executor.request_approval(self.context,action)
        for context in (ExecutionContext('other','coder','code',1),ExecutionContext('task','verifier','code',1)):
            self.assertEqual(self.executor.execute_action(context,Action('fetch_url',{'url':URL})).status,'FAILED')
        with patch('socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('10.0.0.1',443))]):
            self.assertEqual(self.executor.execute_action(self.context,Action('fetch_url',{'url':URL})).status,'FAILED')
        self.assertEqual(self.human.list_requests('task',None),[])
        self.web.fetch_url.assert_not_called()

    def test_default_network_behavior_is_unchanged(self):
        executor=ToolExecutor(self.work,self.human,web=self.web)
        result=executor.execute_action(ExecutionContext('task','coder','code'),Action('fetch_url',{'url':URL}))
        self.assertEqual(result.status,'SUCCEEDED');self.web.fetch_url.assert_called_once_with(URL,20000)
        self.assertEqual(self.human.list_requests('task'),[])

    def test_redirect_scope_and_dns_rebinding_are_enforced_before_connection(self):
        for url in (URL+'?new=1','https://docs.python.org/3/','https://example.com/', 'http://127.0.0.1/'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _SafeRedirect(False,URL).redirect_request(Request(URL),None,302,'',{},url)
        with patch('socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]), \
             patch('socket.socket') as sock:
            with self.assertRaises(ValueError):_public_connection(('docs.python.org',443))
            sock.assert_not_called()
        with patch('socket.socket') as sock:
            _public_connection(('docs.python.org',443))
            sock.return_value.connect.assert_called_once_with(('93.184.216.34',443))

    def test_combined_sensitive_and_permission_constraints_are_both_bound(self):
        from src.tools.approval_policy import bind
        action=Action('fetch_url',{'url':URL})
        with patch('src.tools.executor.inspect_action',side_effect=lambda e,a,n,*,review_findings=None:(bind(a,{'sensitive':'v1'}),True)):
            waiting=self.executor.execute_action(self.context,action)
            record=self.human.get_request('task',waiting.request_id)
            self.assertIn('permission_binding',record['action']);self.assertIn('runtime_binding',record['action'])
            self.human.decide_approval('task',waiting.request_id,'approve')
        with patch('src.tools.executor.inspect_action',side_effect=lambda e,a,n,*,review_findings=None:(bind(a,{'sensitive':'v2'}),True)):
            self.assertEqual(self.executor.execute_action(self.context,action,waiting.request_id).status,'MISMATCH')
        self.web.fetch_url.assert_not_called()

    def test_strict_transport_disables_proxies_and_checks_redirect_before_opening_target(self):
        targets=[]
        class Response:
            headers={'Content-Type':'text/plain'}
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return b'page'
        def opener(*handlers):
            self.assertTrue(any(type(h).__name__=='ProxyHandler' and h.proxies=={} for h in handlers))
            self.assertTrue(any(type(h).__name__=='_PublicHTTPSHandler' for h in handlers))
            redirect=next(h for h in handlers if isinstance(h,_SafeRedirect))
            def open_request(request,**kwargs):
                targets.append(request.full_url)
                redirect.redirect_request(request,None,302,'',{},URL+'?outside=1')
                targets.append(URL+'?outside=1')
                return Response()
            return Mock(open=open_request)
        with patch('src.tools.web.build_opener',side_effect=opener):
            result=WebTools().fetch_url(URL,approved_url=URL)
        self.assertFalse(result.success);self.assertIn('重定向',result.error)
        self.assertEqual(targets,[URL])

    def test_invalid_policy_configuration(self):
        for value in ({'fetch_url':{'requestable_domains':['*'],'reason':'x'}},
                      {'fetch_url':{'requestable_domains':['127.0.0.1'],'reason':'x'}},
                      {'fetch_url':{'requestable_domains':['docs.python.org'],'reason':''}},
                      {'git_push':{}}):
            with self.subTest(value=value),self.assertRaises(ValueError):validate_permission_policy(value)


class CrossProcessPermissionTests(unittest.TestCase):
    evidence = []
    def test_graph_permission_lifecycle(self):
        for mode in ('approve','reject','target_changed','attempt_changed','private','redirect_private','redirect_other_path','policy_revoked'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder,patch.object(runs,'PROJECT_ROOT',Path(folder)):
                root=Path(folder);(root/'tasks').mkdir()
                (root/'tasks/test.json').write_text(json.dumps({'name':'permission-test','goal':'查官方资料并生成报告',
                    'inputs':{},'outputs':['report.md'],'validator':'agent','permission_policy':POLICY}), encoding='utf-8')
                if mode=='private':(root/'private_target').touch()
                if mode.startswith('redirect'):
                    (root/'redirect').write_text('http://127.0.0.1/private' if mode=='redirect_private' else URL+'?other=1', encoding='utf-8')
                def cli(*args, codes=(0,)):
                    result = subprocess.run(
                        [
                            sys.executable,
                            str(PROJECT / "tests/fixtures/permission_worker.py"),
                            str(root),
                            *args,
                        ],
                        cwd=PROJECT,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                        timeout=30,
                    )
                    self.assertIn(result.returncode,codes,result.stdout+result.stderr)
                    return result.stdout
                cli('run','--task','tasks/test.json','--max-revisions','0')
                rid=next((root/'runs').iterdir()).name
                def count():return len((root/'fetches.txt').read_text(encoding="utf-8").splitlines()) if (root/'fetches.txt').exists() else 0
                if mode=='private':
                    self.assertEqual(runs.get_run_status(rid)['status'],'SUCCEEDED')
                    self.assertEqual(list_requests(rid,None),[]);self.assertEqual(count(),0)
                    self.evidence.append({'scenario':mode,'status':'SUCCEEDED','fetch_calls':0,'requests':[]})
                    continue
                self.assertEqual(runs.get_run_status(rid)['status'],'WAITING_APPROVAL');self.assertEqual(count(),0)
                request=list_requests(rid)[0];old=request['id']
                shown=cli('requests','--run-id',rid)
                self.assertIn('One-time permission: fetch_url',shown)
                self.assertIn('/ one action only',shown)
                self.assertIn(URL,shown)
                initial=CheckpointStore(root/'runs'/rid/'checkpoint.sqlite',initialize=False).load()
                self.assertNotIn('fetch_url', initial['continuations']['code']['context']['allowed_tools'])
                cli('resume','--run-id',rid)
                self.assertEqual(list_requests(rid)[0]['id'],old);self.assertEqual(count(),0)
                cli('reject' if mode=='reject' else 'approve','--run-id',rid,'--request-id',old,
                    *(['--reason','改用搜索摘要'] if mode=='reject' else []))
                store=CheckpointStore(root/'runs'/rid/'checkpoint.sqlite',initialize=False)
                if mode in ('target_changed','attempt_changed','policy_revoked'):
                    saved=store.load();continuation=saved['continuations']['code']
                    if mode=='target_changed':continuation['pending']['action']['arguments']['url']=URL+'?v=2'
                    elif mode=='attempt_changed':
                        saved['nodes'][0]['attempt_count']=2;continuation['context']['attempt']=2
                    else:
                        saved['metadata']['task']['permission_policy']['fetch_url']['requestable_domains']=['example.com']
                    store.save(saved)
                cli('resume','--run-id',rid,codes=(0,1) if mode=='attempt_changed' else (0,))
                if mode=='attempt_changed':
                    self.assertEqual(count(),0)
                    self.assertEqual(runs.get_run_status(rid)['status'],'FAILED')
                    self.evidence.append({'scenario':mode,'status':'FAILED (unsafe continuation rejected)','fetch_calls':0,'old_approval_reused':False})
                    continue
                if mode=='target_changed':
                    self.assertEqual(count(),0)
                    request=list_requests(rid)[0];self.assertNotEqual(request['id'],old)
                    cli('approve','--run-id',rid,'--request-id',request['id']);cli('resume','--run-id',rid)
                self.assertEqual(runs.get_run_status(rid)['status'],'SUCCEEDED')
                self.assertEqual(count(),0 if mode in ('reject','policy_revoked') else 1)
                observation=json.loads((root/'coder_observation.json').read_text(encoding="utf-8"))
                self.assertEqual(observation['success'],mode not in ('reject','redirect_private','redirect_other_path','policy_revoked'))
                if mode=='reject':self.assertIn('改用搜索摘要',observation['error'])
                self.assertFalse((root/'redirect_targets.txt').exists())
                saved=store.load();self.assertEqual(saved['nodes'][0]['attempt_count'],2 if mode=='attempt_changed' else 1)
                timing=saved['timing'];before=count();cli('resume','--run-id',rid)
                self.assertEqual(count(),before);self.assertEqual(store.load()['timing'],timing)
                self.assertEqual(len((root/'searches.txt').read_text(encoding="utf-8").splitlines()),1)
                records=list_requests(rid,None)
                events=[e for e in saved['run_events'] if e['event_type']=='human.requested']
                self.assertEqual(len(events),len(records))
                approvals=ApprovalStore(root/'runs'/rid/'approval.sqlite',read_only=True,initialize=False)
                executions={r['id']:approvals.find_execution_for_request(r['id']) for r in records}
                for index, record in enumerate(records):
                    expected_none=(mode in ('reject','policy_revoked') or (mode=='target_changed' and index==0))
                    self.assertEqual(executions[record['id']] is None,expected_none)
                self.evidence.append({'scenario':mode,'run_id':rid,'status':'SUCCEEDED','fetch_calls':count(),
                    'attempt':saved['nodes'][0]['attempt_count'],'repeated_resume_added_calls':0,
                    'forbidden_redirect_received_request':False,'terminal_timing_preserved':True,
                    'requests':[{'id':r['id'],'status':r['status'],'scope':json.loads(r['action']['permission_binding']),
                                 'execution_id':executions[r['id']]['id'] if executions[r['id']] else None,
                                 'execution_status':executions[r['id']]['status'] if executions[r['id']] else None} for r in records]})
