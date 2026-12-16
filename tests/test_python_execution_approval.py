"""Cross-process tests for Coder/local/final verifier execution boundaries."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.application import runs
from src.application.human_requests import list_requests
from src.orchestration.checkpoints import CheckpointStore

PROJECT=Path(__file__).resolve().parents[1]
WORKER=PROJECT/'tests/fixtures/python_approval_worker.py'


class PythonApprovalTests(unittest.TestCase):
    def run_case(self,stage,mutation):
        with tempfile.TemporaryDirectory() as folder,patch.object(runs,'PROJECT_ROOT',Path(folder)):
            root=Path(folder);(root/'tasks').mkdir()
            (root/'tasks/data.txt').write_text('input', encoding='utf-8')
            (root/'tasks/test.json').write_text(json.dumps({'name':'test','goal':'交付模块并独立测试',
                'inputs':{'data.txt':'data.txt'},'outputs':['heap.py','helpers.py'],'validator':'agent'}), encoding='utf-8')
            def cli(*args, codes=(0,)):
                result = subprocess.run(
                    [sys.executable, str(WORKER), str(root), *args],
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
            workspace=next((root/'runs').iterdir());rid=workspace.name
            store=CheckpointStore(workspace/'checkpoint.sqlite',initialize=False)
            def pending():
                saved=store.load();body=next(iter(saved['continuations'].values()))
                phase=body.get('stage','coder')
                state=body['verifier'] if phase!='coder' else body
                return saved,body,state,phase
            def approve(request): cli('approve','--run-id',rid,'--request-id',request['id'])
            def launches():
                p=root/'launches.jsonl'
                return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
            for _ in range(3):
                saved,body,state,phase=pending()
                if phase==stage: break
                approve(list_requests(rid)[0]);cli('resume','--run-id',rid)
            self.assertEqual(phase,stage)
            self.assertEqual(sum(r['phase']==stage for r in launches()),0)
            request=list_requests(rid)[0];old=request['id']
            self.assertEqual(request['action_name'],'run_python')
            binding=json.loads(request['action']['runtime_binding'])
            self.assertEqual(binding['phase'],stage)
            self.assertIn('helpers.py',[f['path'] for f in binding['manifest']])
            if mutation == 'none':
                for _ in range(2):
                    cli('resume', '--run-id', rid)
                    self.assertEqual(list_requests(rid)[0]['id'], old)
                    self.assertEqual(sum(r['phase'] == stage for r in launches()), 0)
                    self.assertEqual(pending()[2]['step'], state['step'])
            source=Path(state['workspace'])
            expected_path=None
            if mutation=='reject':
                cli('reject','--run-id',rid,'--request-id',old,'--reason','不执行这份代码')
                cli('resume','--run-id',rid,codes=(0,1))
                self.assertEqual(sum(r['phase']==stage for r in launches()),0)
                if stage=='coder': self.assertTrue((root/'coder_received_rejection').exists())
                else: self.assertEqual(runs.get_run_status(rid)['status'],'FAILED')
                return
            approve(request)
            if mutation!='none':
                if mutation=='config': (root/'changed_config').touch()
                else:
                    expected_path={'entry':'heap.py' if stage=='coder' else 'verification_tests/check.py',
                        'helpers':'helpers.py','input':'data.txt','artifact':'heap.py'}[mutation]
                    p=source/expected_path;p.chmod(0o644);p.write_text(p.read_text(encoding="utf-8") + '\n# changed\n', encoding='utf-8')
                cli('resume','--run-id',rid)
                self.assertEqual(sum(r['phase']==stage for r in launches()),0)
                new=list_requests(rid)[0]
                self.assertNotEqual(new['id'],old)
                self.assertEqual(new['attempt'],1)
                approve(new);request=new
            cli('resume','--run-id',rid)
            executed=[r for r in launches() if r['phase']==stage]
            self.assertEqual(len(executed),1)
            if expected_path: self.assertIn('# changed',executed[0]['files'][expected_path])
            if stage!='coder': self.assertEqual(executed[0]['entry'],'verification_tests/check.py')
            # Finish remaining stages, then verify completed recovery does not rerun.
            for _ in range(3):
                requests=list_requests(rid)
                if not requests: break
                approve(requests[0]);cli('resume','--run-id',rid)
            self.assertEqual(runs.get_run_status(rid)['status'],'SUCCEEDED')
            timing=store.load()['timing']
            count=len(launches());cli('resume','--run-id',rid)
            self.assertEqual(store.load()['timing'], timing)
            self.assertEqual(len(launches()),count)
            self.assertTrue(all(n==1 for n in runs.get_run_metrics(rid)['node_execution_counts'].values()))
            events=store.load()['run_events']
            ids={e['data']['request_id'] for e in events if e['event_type']=='human.requested'}
            self.assertIn(old,ids);self.assertIn(request['id'],ids)

    def test_all_three_execution_paths(self):
        for stage in ('coder','local_verifier','final_verifier'):
            for mutation in ('none','entry','helpers','input','config','reject')+(() if stage=='coder' else ('artifact',)):
                with self.subTest(stage=stage,mutation=mutation):
                    self.run_case(stage,mutation)

class SnapshotBoundaryTests(unittest.TestCase):
    def test_unsafe_files_are_rejected_before_request(self):
        from src.hitl.service import ExecutionContext, HumanApprovalService
        from src.hitl.store import ApprovalStore
        from src.orchestration.models import Action
        from src.tools.executor import ToolExecutor
        class Runner:
            def execution_config(self):
                return {'image':'fixed-image', 'network':'none'}
            def run_snapshot(self, *args):
                raise AssertionError('unsafe snapshot must not execute')
        for mode in ('symlink', 'unsupported', 'oversize', 'code_output', 'escape_entry'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                root=Path(folder); work=root/'work'; work.mkdir()
                (work/'main.py').write_text('print(1)', encoding='utf-8')
                human=HumanApprovalService(ApprovalStore(root/'approval.sqlite'))
                outputs=()
                entry='main.py'
                if mode=='symlink':
                    (root/'secret.txt').write_text('outside', encoding='utf-8')
                    try:
                        (work/'alias.txt').symlink_to(root/'secret.txt')
                    except OSError as exc:
                        if getattr(exc, 'winerror', None) == 1314:
                            self.skipTest('Windows symlink privilege is unavailable')
                        raise
                elif mode=='unsupported': (work/'binary.bin').write_bytes(b'\x00')
                elif mode=='oversize': (work/'large.txt').write_bytes(b'x'*(8*1024*1024+1))
                elif mode=='code_output': outputs=('main.py',)
                else: entry='../outside.py'
                executor=ToolExecutor(work,human,runner=Runner(),writable_outputs=outputs)
                result=executor.execute_action(ExecutionContext('task','coder','code',1),Action('run_python',{'path':entry}))
                self.assertEqual(result.status,'FAILED')
                self.assertEqual(human.list_requests('task'),[])
