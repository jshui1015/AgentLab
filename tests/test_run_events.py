"""Controlled clocks and real SQLite state; no model needed for timing arithmetic."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.application import runs
from src.hitl.service import HumanApprovalService, ExecutionContext
from src.hitl.store import ApprovalStore
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import AgentProfile
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler
from tests.test_graph_revision import row


class RunEventTests(unittest.TestCase):
    def registry(self):
        registry=AgentRegistry()
        for role in ('coder','verifier'):
            registry.register(AgentProfile(role,role,(role,),()))
        return registry

    def test_wait_delayed_resume_completion_and_repeat_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);run_id='e'*32;workspace=root/'runs'/run_id
            store=CheckpointStore(workspace/'checkpoint.sqlite')
            human=HumanApprovalService(ApprovalStore(workspace/'approval.sqlite'))
            clock=[0.0]
            epoch=datetime(2026,11,13,tzinfo=timezone.utc)
            utc=lambda:(epoch+timedelta(seconds=clock[0])).isoformat()
            plan=json.dumps({'subtasks':[row('code','coder')]})
            calls=[]
            def handler(node, dependencies):
                calls.append(node.attempt_count)
                if '__continuation__' not in dependencies:
                    clock[0]=10
                    request=human.request_clarification(ExecutionContext(run_id,'coder','code',1),'排序规则？')
                else:
                    request=human.get_request(run_id,dependencies['__continuation__']['request_id'])
                if request['status']=='PENDING':
                    return {'success':False,'status':'WAITING_HUMAN','request_id':request['id'],
                            'continuation':{'request_id':request['id']}}
                clock[0]+=5
                return {'success':True}
            def execute(resume=False):
                return GraphScheduler(self.registry(),{'coder':handler}).run(plan,run_id,store,resume=resume)
            with patch('src.orchestration.run_events.utc_now',side_effect=utc), \
                 patch('src.orchestration.run_events.time.monotonic',side_effect=lambda:clock[0]), \
                 patch('src.hitl.service.utc_now',side_effect=utc),patch.object(runs,'PROJECT_ROOT',root):
                execute()
                for instant in (20,30):
                    clock[0]=instant;execute(True)
                request=human.list_requests(run_id)[0]
                clock[0]=40;human.answer_request(run_id,request['id'],'按名称排序')
                clock[0]=60;result=execute(True)
                self.assertEqual(result['status'],'SUCCEEDED')
                snapshot_bytes=store.path.read_bytes()
                metrics=runs.get_run_metrics(run_id)
                self.assertEqual(store.path.read_bytes(),snapshot_bytes)
                self.assertEqual(metrics['total_elapsed_seconds'],65)
                self.assertEqual(metrics['active_elapsed_seconds'],15)
                self.assertEqual(metrics['human_wait_elapsed_seconds'],30)
                self.assertEqual(metrics['execution_count'],1)
                clock[0]=100;execute(True)
                repeated=runs.get_run_metrics(run_id)
                for key in ('total_elapsed_seconds','active_elapsed_seconds','human_wait_elapsed_seconds','execution_count'):
                    self.assertEqual(metrics[key],repeated[key])
                events=store.load()['run_events']
                self.assertEqual([e['seq'] for e in events],list(range(1,len(events)+1)))
                self.assertEqual(len({e['id'] for e in events}),len(events))
                for kind in ('task.started','task.finished','human.requested','human.resolved',
                             'subtask.attempt.started','subtask.attempt.finished'):
                    self.assertEqual(sum(e['event_type']==kind for e in events),1,kind)
                self.assertEqual(sum(e['event_type']=='run.resumed' for e in events),4)
                self.assertNotIn('按名称排序',json.dumps(events,ensure_ascii=False))
                self.assertEqual(calls,[1,1,1,1])

    def test_forced_stop_only_accounts_through_last_successful_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            store=CheckpointStore(Path(folder)/"checkpoint.sqlite")
            clock=[0.0]
            def handler(*args):
                clock[0]=12
                raise KeyboardInterrupt()
            plan=json.dumps({'subtasks':[row('a','coder')]})
            with patch('src.orchestration.run_events.time.monotonic',side_effect=lambda:clock[0]):
                with self.assertRaises(KeyboardInterrupt):
                    GraphScheduler(self.registry(),{'coder':handler}).run(plan,'task',store)
            saved=store.load()
            self.assertEqual(saved['timing']['active_elapsed_seconds'],0)
            self.assertIsNone(saved['timing']['total_elapsed_seconds'])
            self.assertEqual(saved['nodes'][0]['attempt_count'],1)
            self.assertFalse(any(e['event_type']=='task.finished' for e in saved['run_events']))

    def test_one_revision_reexecutes_two_nodes_once(self):
        counts={}
        def handler(node, deps):
            counts[node.id]=counts.get(node.id,0)+1
            if node.id=='v':
                return {'success':counts['v']==2,'revision_required':counts['v']==1}
            return {'success':True}
        plan=json.dumps({'subtasks':[row('a','coder'),row('b','coder',('a',)),row('v','verifier',('b',))]})
        result=GraphScheduler(self.registry(),{'coder':handler,'verifier':handler}).run(plan,'task')
        self.assertEqual(result['revision_count'],1)
        self.assertEqual(counts,{'a':2,'b':2,'v':2})
        revisions=[e for e in result['run_events'] if e['event_type']=='revision.started']
        self.assertEqual(len(revisions),1)
        self.assertEqual(revisions[0]['data']['revision_no'],1)
        self.assertEqual(set(revisions[0]['data']['affected_subtask_ids']),{'a','b','v'})

    def test_legacy_checkpoint_keeps_cross_resume_metrics_unknown(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);run_id='f'*32
            store=CheckpointStore(root/'runs'/run_id/'checkpoint.sqlite')
            plan=json.dumps({'subtasks':[row('a','coder')]})
            scheduler=GraphScheduler(self.registry(),{'coder':lambda *a:{'success':True}})
            scheduler.run(plan,run_id,store)
            state=store.load();state.pop('timing');state.pop('run_events');store.save(state)
            scheduler.run(plan,run_id,store,resume=True)
            with patch.object(runs,'PROJECT_ROOT',root):
                metrics=runs.get_run_metrics(run_id)
            self.assertEqual(metrics['execution_count'],1)
            for field in ('total_elapsed_seconds','active_elapsed_seconds','human_wait_elapsed_seconds'):
                self.assertIsNone(metrics[field])
