"""Short-path call counts and concurrent-handler checkpoint safety."""
import contextlib
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from src.application import runs
from src.orchestration.artifacts import validate_contracts
from src.orchestration.checkpoints import CheckpointStore, RecoveryRequired
from src.orchestration.context import dependency_summary, model_history, parallel_node, relevant_messages
from src.orchestration.models import Action, AgentProfile, Task
from src.orchestration.planning import short_plan
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler, parse_plan


def registry():
    result=AgentRegistry()
    for role in ('coder','verifier','researcher'):
        result.register(AgentProfile(role,role,(role,)))
    return result


def row(identity, dependencies=(), role='coder', output=None):
    return {'id':identity,'goal':identity,'capability':role,'dependencies':list(dependencies),
        'inputs':[],'outputs':[] if role!='coder' else [output or identity+'.md'],
        'acceptance_criteria':['check']}


class ShortPlanTests(unittest.TestCase):
    def test_known_algorithms_have_one_coder_and_independent_verifier(self):
        for goal in ('实现 Dijkstra 最短路径','实现 MinHeap 并测试','实现斐波那契'):
            with self.subTest(goal=goal):
                task=Task(goal,Path('/tmp'),output_files=('solution.py','test_solution.py','README.md'))
                plan=short_plan(task);nodes=parse_plan(plan,task.id,registry())
                self.assertEqual([n.assigned_agent_id for n in nodes],['coder','verifier'])
                validate_contracts(task,nodes,nodes[-1])
                self.assertEqual(set(nodes[0].output_files),set(task.output_files))

    def test_external_or_complex_work_keeps_model_planning(self):
        for goal in ('搜索 Dijkstra 最新资料','实现 Fibonacci 并推送 GitHub','多模块最小堆服务和数据库','实现一般应用',
                     '实现最小堆，请先安排独立 Researcher 节点',
                     '支持负权边，Researcher 比较 Dijkstra 与 Bellman–Ford，Coder 显式依赖其分析'):
            self.assertIsNone(short_plan(Task(goal,Path('/tmp'),output_files=('solution.py',))))

    def test_short_path_skips_planning_and_negotiation_models_and_persists_choice(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'tasks').mkdir()
            config=root/'tasks/algo.json';config.write_text(json.dumps({'name':'fibonacci','goal':'实现斐波那契并测试',
                'inputs':{},'outputs':['solution.py','test_solution.py'],'validator':'agent'}))
            agents=[]
            def factory(*args):
                agent=Mock();agent.history=[];agents.append(agent)
                agent.client.complete.side_effect=AssertionError('short path must not call planner/accept models')
                return agent
            def execute(task,*args,**kwargs):
                self.assertNotIn('git_commit',args[2].allowed_tools)
                self.assertNotIn('fetch_url',args[2].allowed_tools)
                for path in task.output_files:(task.workspace/path).write_text('code')
                return {'status':'SUCCEEDED','events':[]}
            phases=[]
            def verify(*args,**kwargs):
                phases.append(kwargs['executor'].execution_phase);return {'success':True}
            with patch.object(runs,'PROJECT_ROOT',root),patch.object(runs,'load_settings',return_value=object()), \
                 patch.object(runs,'create_agent',side_effect=factory),patch.object(runs,'run_tool_loop',side_effect=execute), \
                 patch.object(runs,'verify_with_agent',side_effect=verify),patch.dict('os.environ',{'AGENTLAB_PYTHON_APPROVAL':'risk'}):
                result=runs.start_run(config)
                self.assertEqual(result['status'],'SUCCEEDED');self.assertEqual(result['planning_mode'],'short')
                self.assertEqual(phases,['final_verifier'])
                for agent in agents:agent.client.complete.assert_not_called()
                saved=runs.read_run_checkpoint(result['run_id'])
                self.assertEqual(sum(e.get('event_type')=='negotiation.skipped' for e in saved['events']),2)
                again=runs.resume_run(result['run_id'])
                self.assertEqual(again['planning_mode'],'short');self.assertEqual(phases,['final_verifier'])

    def test_compact_context_retains_human_facts_and_latest_content(self):
        body={'success':True,'feedback':'x'*2000,'artifacts':{'large.py':'x'*20000},
              'execution':{'events':[{
                  'action':'run_python','arguments':{'path':'tests.py'},'status':'SUCCEEDED',
                  'result':{'output':'Ran 16 tests in 0.1s\n', 'error':'OK'},
              }]},'human_clarifications':[{'answer':'按名称排序'}]}
        summary=dependency_summary(body)
        self.assertNotIn('execution',summary);self.assertNotIn('artifacts',summary)
        self.assertEqual(summary['human_clarifications'],body['human_clarifications'])
        self.assertEqual(summary['test_results'],[{
            'path':'tests.py','status':'SUCCEEDED','summary':'Ran 16 tests in 0.1s\nOK',
        }])
        history=[{'role':'system','content':'system'}, {'role':'assistant','content':json.dumps({
            'name':'write_file','arguments':{'path':'large.py','content':'code'*2000}})}]
        history += [{'role':'user','content':'keep'}]*10
        compact=model_history(history)
        self.assertLess(len(json.dumps(compact)),len(json.dumps(history)))
        self.assertEqual(compact[-8:],history[-8:]);self.assertIn('codecode',history[1]['content'])
        compact_action=json.loads(compact[1]['content'])
        self.assertTrue(compact_action['arguments']['content_omitted'])
        self.assertEqual(compact_action['arguments']['content_sha256'],
                         hashlib.sha256(('code'*2000).encode()).hexdigest())
        self.assertNotIn('正文已省略',compact[1]['content'])
        messages=[{'id':'a','subtask_id':'other','content':'other'}, {'id':'b','subtask_id':None,'content':'human'},
                  {'id':'c','subtask_id':'mine','content':'mine'}]
        self.assertEqual([m['id'] for m in relevant_messages(messages,'mine')],['b','c'])


class ParallelSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=CheckpointStore(Path(self.temp.name)/'checkpoint.sqlite')
        self.plan=json.dumps({'subtasks':[row('a'),row('b'),row('verify',('a','b'),'verifier')]})

    def scheduler(self, handler, **kwargs):
        return GraphScheduler(registry(),{'coder':handler,'verifier':handler},max_workers=2,
                              parallel_eligible=lambda n:n.assigned_agent_id=='coder',**kwargs)

    def test_independent_handlers_overlap_final_waits_and_only_main_thread_saves(self):
        barrier=threading.Barrier(2);completed=set();lock=threading.Lock();main=threading.get_ident()
        original=self.store.save
        def save(payload):
            self.assertEqual(threading.get_ident(),main);original(payload)
        def handler(node,inputs):
            if node.id=='verify':
                self.assertEqual(completed,{'a','b'});return {'success':True}
            self.assertEqual(parallel_node.get(),node.id)
            barrier.wait(timeout=5)
            self.assertTrue(self.store.load()['phase'].startswith('parallel:'))
            with lock:completed.add(node.id)
            return {'success':True,'artifacts':{node.id+'.md':node.id}}
        with patch.object(self.store,'save',side_effect=save):
            result=self.scheduler(handler).run(self.plan,'task',self.store)
        self.assertEqual(result['status'],'SUCCEEDED')
        self.assertEqual([n['attempt_count'] for n in result['subtasks']],[1,1,1])
        self.assertTrue(any(e.get('event_type')=='execution.parallel_batch' for e in result['events']))
        self.assertEqual(self.store.load()['phase'],'safe')

    def test_parallel_wait_retains_sibling_and_resumes_original_attempt(self):
        calls=[];barrier=threading.Barrier(2)
        def handler(node,inputs):
            calls.append(node.id)
            if node.id in ('a','b') and '__continuation__' not in inputs:barrier.wait(timeout=5)
            if node.id=='a' and '__continuation__' not in inputs:
                return {'success':False,'status':'WAITING_HUMAN','continuation':{'step':1}}
            return {'success':True}
        scheduler=self.scheduler(handler)
        first=scheduler.run(self.plan,'task',self.store)
        self.assertEqual(first['status'],'WAITING_HUMAN')
        self.assertEqual(self.store.load()['phase'],'safe')
        second=scheduler.run(self.plan,'task',self.store,resume=True)
        self.assertEqual(second['status'],'SUCCEEDED');self.assertEqual(calls.count('b'),1)
        self.assertEqual([n['attempt_count'] for n in second['subtasks']],[1,1,1])

    def test_interrupted_parallel_handler_is_not_automatically_replayed(self):
        barrier=threading.Barrier(2)
        def handler(node,inputs):
            barrier.wait(timeout=5)
            if node.id=='a':raise KeyboardInterrupt()
            return {'success':True}
        with self.assertRaises(KeyboardInterrupt):self.scheduler(handler).run(self.plan,'task',self.store)
        self.assertTrue(self.store.load()['phase'].startswith('parallel:'))
        with self.assertRaises(RecoveryRequired):self.scheduler(handler).run(self.plan,'task',self.store,resume=True)

    def test_shared_outputs_and_dependencies_are_not_parallelized(self):
        for plan in (json.dumps({'subtasks':[row('a',output='same.md'),row('b',output='same.md')]}),
                     json.dumps({'subtasks':[row('a'),row('b',('a',))]})):
            with self.subTest(plan=plan):
                threads=[]
                def handler(node,inputs):threads.append(threading.get_ident());return {'success':True}
                result=self.scheduler(handler).run(plan,'task')
                self.assertEqual(result['status'],'SUCCEEDED')
                self.assertEqual(threads,[threading.get_ident(),threading.get_ident()])
                self.assertFalse(any(e.get('event_type')=='execution.parallel_batch' for e in result['events']))

    def test_parallel_failure_cancels_dependents_but_keeps_independent_result(self):
        barrier=threading.Barrier(2)
        def handler(node,inputs):
            barrier.wait(timeout=5)
            return {'success':node.id=='b'}
        result=self.scheduler(handler).run(self.plan,'task',self.store)
        self.assertEqual({n['id']:n['status'] for n in result['subtasks']},{'a':'FAILED','b':'SUCCEEDED','verify':'CANCELLED'})

    def test_multiple_parallel_human_requests_are_saved_and_resolved_once(self):
        from src.hitl.service import ExecutionContext, HumanApprovalService
        from src.hitl.store import ApprovalStore
        service=HumanApprovalService(ApprovalStore(self.store.path.parent/'approval.sqlite'))
        barrier=threading.Barrier(2);calls={'a':0,'b':0}
        def handler(node,inputs):
            if node.id=='verify':return {'success':True}
            calls[node.id]+=1
            if '__continuation__' in inputs:
                request=service.get_request('task',inputs['__continuation__']['request_id'])
                return {'success':request['status']=='ANSWERED'}
            barrier.wait(timeout=5)
            request=service.request_clarification(ExecutionContext('task','coder',node.id,node.attempt_count),'明确 '+node.id)
            return {'success':False,'status':'WAITING_HUMAN','request_id':request['id'],
                    'continuation':{'request_id':request['id']}}
        scheduler=self.scheduler(handler)
        result=scheduler.run(self.plan,'task',self.store)
        self.assertEqual(result['status'],'WAITING_HUMAN')
        self.assertEqual(set(self.store.load()['continuations']),{'a','b'})
        for request in service.list_requests('task'):
            service.answer_request('task',request['id'],'继续')
        result=scheduler.run(self.plan,'task',self.store,resume=True)
        self.assertEqual(result['status'],'SUCCEEDED')
        self.assertEqual(calls,{'a':2,'b':2})
        events=self.store.load()['run_events']
        self.assertEqual(sum(e['event_type']=='human.requested' for e in events),2)
        self.assertEqual(sum(e['event_type']=='human.resolved' for e in events),2)
        self.assertEqual([e['seq'] for e in events],list(range(1,len(events)+1)))


class ParallelApplicationTests(unittest.TestCase):
    def test_research_without_a_web_enabled_role_fails_before_planning(self):
        from types import SimpleNamespace

        roles = {
            "coordinator": {"title": "Coordinator", "role": "supervisor", "prompt": "Coordinate.", "tools": []},
            "writer": {"title": "Writer", "role": "coder", "prompt": "Write.", "tools": ["write_file"]},
            "reviewer": {"title": "Reviewer", "role": "verifier", "prompt": "Review.", "tools": []},
        }
        model = Mock()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tasks").mkdir()
            configuration = root / "tasks" / "report.json"
            configuration.write_text(json.dumps({
                "name": "report", "goal": "Research a recent event using public sources.",
                "inputs": {}, "outputs": ["report.md", "sources.md"], "validator": "agent",
                "planning": {"needs_research": True},
            }), encoding="utf-8")
            with (patch.object(runs, "PROJECT_ROOT", root),
                  patch.object(runs, "load_settings", return_value=object()),
                  patch.object(runs, "create_agent", return_value=SimpleNamespace(client=model))):
                result = runs.start_run(configuration, scenario_roles=roles)
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("web_search or fetch_url", result["error"])
        self.assertEqual(model.mock_calls, [])

    def test_real_graph_handlers_use_disjoint_workspaces_and_bounded_context(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'tasks').mkdir()
            task=root/'tasks/modules.json';task.write_text(json.dumps({'name':'modules','goal':'实现两个独立模块，分别交付',
                'inputs':{},'outputs':['a.py','b.py'],'validator':'agent'}))
            plan=json.dumps({'subtasks':[row('a',output='a.py'),row('b',output='b.py'),
                {**row('verify',('a','b'),'verifier'),'inputs':['a.py','b.py']}]})
            class Model:
                def complete(self,messages):
                    if 'subtasks' in messages[0]['content']:return plan
                    return '{"name":"accept_task","arguments":{}}'
            barrier=threading.Barrier(2);workspaces=[];prompts=[];lock=threading.Lock()
            initialize_approvals = runs.ApprovalStore._initialize
            def execute(local, agent, executor, execution_context, **kwargs):
                self.assertEqual(approval_initialization.call_count, 1)
                with lock:
                    workspaces.append(local.workspace);prompts.append(json.loads(agent.history[0]['content']))
                barrier.wait(timeout=5)
                output=local.output_files[0];other='b.py' if output=='a.py' else 'a.py'
                self.assertFalse((local.workspace/other).exists())
                outcome = executor.execute_action(
                    execution_context, Action("write_file", {"path": output, "content": output}),
                )
                self.assertEqual(outcome.status, "SUCCEEDED", outcome)
                return {'status':'SUCCEEDED','events':[]}
            def review(local,*args,**kwargs):
                for output in local.output_files:self.assertTrue((local.workspace/output).is_file())
                return {'success':True}
            with patch.object(runs,'PROJECT_ROOT',root),patch.object(runs,'load_settings',return_value=object()), \
                 patch.object(runs,'create_agent',side_effect=lambda *a:SimpleNamespace(client=Model(),history=[])), \
                 patch.object(runs,'run_tool_loop',side_effect=execute),patch.object(runs,'verify_with_agent',side_effect=review), \
                 patch.object(runs.ApprovalStore, '_initialize', autospec=True,
                              side_effect=initialize_approvals) as approval_initialization:
                result=runs.start_run(task,max_workers=2)
            self.assertEqual(result['status'],'SUCCEEDED',result.get('error'))
            self.assertEqual(approval_initialization.call_count, 1)
            self.assertEqual(len(set(workspaces)),2)
            self.assertCountEqual([p["output_files"] for p in prompts], [["a.py"], ["b.py"]])
            self.assertTrue(all(not p["input_files"] for p in prompts))
            self.assertEqual((Path(result['workspace'])/'a.py').read_text(),'a.py')
            self.assertEqual((Path(result['workspace'])/'b.py').read_text(),'b.py')

class OutputCollectionTests(unittest.TestCase):
    def test_untouched_declared_outputs_do_not_become_empty_files(self):
        from src.hitl.service import ExecutionContext
        from src.orchestration.models import ToolResult
        from src.sandbox.execution_snapshot import ExecutionSnapshot
        class Runner:
            def execution_config(self):return {'image':'test'}
            def run_snapshot(self,root,entry,outputs,paths):
                (outputs/'report.txt').write_text('generated')
                return ToolResult(True)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'main.py').write_text('pass');(root/'old.md').write_text('old')
            snapshot=ExecutionSnapshot(root,'main.py',Runner(),('README.md','report.txt','old.md'),
                context=ExecutionContext('task','coder','code',1))
            try:
                self.assertTrue(snapshot.execute(Runner()).success)
                self.assertFalse((root/'README.md').exists())
                self.assertEqual((root/'report.txt').read_text(),'generated')
                self.assertEqual((root/'old.md').read_text(),'old')
            finally:snapshot.close()


class VerifierPrefetchTests(unittest.TestCase):
    def test_declared_small_files_are_prefetched_and_large_files_remain_explicit_reads(self):
        from src.evaluation.verifier import verify_with_agent
        class Client:
            def complete(self,messages):
                self.payload=json.loads(messages[1]['content'])
                return '{"name":"finish","arguments":{"passed":false,"feedback":"review"}}'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'solution.py').write_text('def f():return 1')
            (root/'large.py').write_text('#' * 13000)
            (root/'private.txt').write_text('not declared')
            client=Client();verify_with_agent(Task('review',root,output_files=('solution.py','large.py')),client)
            self.assertEqual(client.payload['files'],{'solution.py':'def f():return 1'})
            self.assertNotIn('not declared',json.dumps(client.payload))
