import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

from src.agents.json_agent import JsonAgent
from src.hitl.service import ExecutionContext
from src.llm.actions import parse_action
from src.llm.scripted import ScriptedClient
from src.orchestration.models import AgentProfile, Task
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler
from src.orchestration.tool_loop import run_tool_loop


DEFECT = dict(path='app.py', command='GET /sessions', expected='HTTP 200',
              actual='HTTP 500: unresolved template token')


class InternalDefectTests(unittest.TestCase):
    def test_report_is_recorded_without_human_request_or_file_write(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = JsonAgent(ScriptedClient([json.dumps(dict(name='report_defect', arguments=DEFECT))]))
            executor = Mock()
            task = Task('test HTTP', Path(folder), input_files=('app.py',), output_files=('test_rules.py',))
            result = run_tool_loop(task, agent, executor,
                ExecutionContext('run', 'arbitrary-test-role', 'tests', 1, ('read_file',)),
                allow_defect_reports=True)
            self.assertEqual(result['status'], 'FAILED')
            self.assertEqual(result['defect_report']['defects'][0]['files'], ['app.py'])
            self.assertEqual(result['events'][-1]['status'], 'DEFECT_REPORTED')
            executor.human.request_clarification.assert_not_called()
            executor.execute_action.assert_not_called()

    def test_out_of_scope_report_cannot_route(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = JsonAgent(ScriptedClient([json.dumps(dict(name='report_defect', arguments=DEFECT))]))
            result = run_tool_loop(Task('test', Path(folder)), agent, Mock(),
                ExecutionContext('run', 'tester', 'tests', 1, ('read_file',)),
                allow_defect_reports=True, max_steps=1)
            self.assertNotIn('defect_report', result)
            self.assertEqual(result['events'][0]['status'], 'FAILED')

    def test_empty_report_is_invalid(self):
        with self.assertRaises(ValueError):
            parse_action(json.dumps(dict(name='report_defect', arguments={**DEFECT, 'actual': ' '})))

    def graph(self, *, always_fail=False, path='app.py', duplicate=False, revisions=1):
        registry = AgentRegistry()
        for actor, role in [('builder', 'coder'), ('tester', 'coder'), ('publisher', 'coder'), ('checker', 'verifier')]:
            registry.register(AgentProfile(actor, role, (actor,), ()))
        def row(identity, actor, deps, inputs, outputs):
            return dict(id=identity, goal=identity, capability=actor, dependencies=deps,
                        inputs=inputs, outputs=outputs, acceptance_criteria=['correct'])
        rows = [row('impl-core', 'builder', [], [], ['app.py']),
                row('handoff', 'publisher', ['impl-core'], ['app.py'], ['interfaces.md']),
                row('impl-tests', 'tester', ['handoff'], ['app.py', 'interfaces.md'], ['test_rules.py']),
                row('release', 'publisher', ['impl-tests'], ['test_rules.py'], ['README.md']),
                row('qa', 'checker', ['release'], ['README.md'], []),
                row('independent', 'builder', [], [], ['other.py'])]
        if duplicate:
            rows[1]['outputs'].append('app.py')
        calls = Counter()
        def handler(node, inputs):
            calls[node.id] += 1
            if node.id == 'impl-core' and calls[node.id] == 2:
                self.assertIn('HTTP 500', inputs['__revision__']['defects'][0]['actual'])
            if node.id == 'impl-tests' and (always_fail or calls[node.id] == 1):
                review = dict(success=False, revision_required=True, feedback='repair template rendering',
                    defects=[{**{k: DEFECT[k] for k in ('command', 'expected', 'actual')}, 'files': [path]}])
                return dict(success=False, execution={'defect_report': review}, local_verification=review)
            return dict(success=True, artifacts={p: 'content' for p in node.output_files})
        result = GraphScheduler(registry, {p.id: handler for p in registry.find()}, max_revisions=revisions).run(
            json.dumps({'subtasks': rows}), 'task')
        return result, calls

    def test_transitive_owner_is_repaired_before_tests_release_and_qa(self):
        result, calls = self.graph()
        self.assertEqual(result['status'], 'SUCCEEDED')
        self.assertEqual(calls, {'impl-core': 2, 'handoff': 2, 'impl-tests': 2, 'release': 1, 'qa': 1, 'independent': 1})
        self.assertEqual(result['revision_count'], 1)

    def test_foreign_or_ambiguous_files_never_reopen_owner(self):
        for options in (dict(path='other.py'), dict(duplicate=True)):
            with self.subTest(options=options):
                result, calls = self.graph(**options)
                self.assertEqual(result['status'], 'FAILED')
                self.assertEqual(calls['impl-core'], 1)
                self.assertTrue(any(e.get('event_type') == 'defect.unroutable' for e in result['events']))

    def test_application_routes_tool_report_and_preserves_test_draft(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from tests.test_application_runs import ApplicationRunTests
        from src.application import runs
        fixture = ApplicationRunTests()
        fixture.setUp()
        try:
            fixture.plan = json.dumps({'subtasks': [
                dict(id='core', goal='build', capability='coder', dependencies=[], inputs=[],
                     outputs=['report.md'], acceptance_criteria=['correct']),
                dict(id='tests', goal='test', capability='coder', dependencies=['core'], inputs=['report.md'],
                     outputs=['test_rules.py'], acceptance_criteria=['correct']),
                dict(id='qa', goal='review', capability='verifier', dependencies=['core', 'tests'],
                     inputs=['report.md', 'test_rules.py'], outputs=[], acceptance_criteria=['correct'])]})
            first = True
            calls = Counter()
            def create(*args):
                nonlocal first
                responses = [fixture.plan] if first else ['{"name":"accept_task","arguments":{}}'] * 10
                first = False
                return SimpleNamespace(client=ScriptedClient(responses), history=[])
            def execute(task, agent, executor, context, **kwargs):
                self.assertTrue(kwargs['allow_defect_reports'])
                calls[context.subtask_id] += 1
                if context.subtask_id == 'tests' and calls['tests'] == 1:
                    (task.workspace / 'test_rules.py').write_text('# original failing regression')
                    review = dict(success=False, revision_required=True, feedback='bad report',
                        defects=[dict(command='check report', expected='correct', actual='wrong', files=['report.md'])])
                    return dict(status='FAILED', events=[], defect_report=review)
                if context.subtask_id == 'tests':
                    self.assertEqual((task.workspace / 'test_rules.py').read_text(), '# original failing regression')
                for path in task.output_files:
                    (task.workspace / path).write_text('verified content')
                return dict(status='SUCCEEDED', events=[{'action':'run_python','arguments':{'path':'test_rules.py'},'result':{'success':True,'output':'regression passed'}}] if context.subtask_id == 'tests' else [])
            with patch.object(runs, 'load_settings', return_value=object()), \
                 patch.object(runs, 'create_agent', side_effect=create), \
                 patch.object(runs, 'run_tool_loop', side_effect=execute), \
                 patch.object(runs, 'verify_with_agent', return_value={'success': True}):
                result = runs.start_run(fixture.task_path, max_workers=1)
            self.assertEqual(result['status'], 'SUCCEEDED', result)
            self.assertEqual(calls, {'core': 2, 'tests': 2})
        finally:
            fixture.doCleanups()

    def test_rework_exhaustion_is_bounded(self):
        result, calls = self.graph(always_fail=True)
        self.assertEqual(result['status'], 'FAILED')
        self.assertEqual(calls['impl-core'], 2)
        self.assertEqual(result['revision_count'], 1)


if __name__ == '__main__':
    unittest.main()
