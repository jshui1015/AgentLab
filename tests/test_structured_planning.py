import unittest
from pathlib import Path
from src.orchestration.models import Task
from src.orchestration.planning import preserve_analysis_dependency, short_plan, validate_planning, validate_collaboration
from src.orchestration.scheduler import parse_plan
from tests.test_graph_performance import registry


class StructuredPlanningTests(unittest.TestCase):
    def test_analysis_before_implementation_preserved_when_model_omits_it(self):
        request = ("请先比较 Dijkstra 和 Bellman–Ford，给出算法选型，并明确三类边界。"
                   "再根据分析结论用 Python 实现模块，最后实际运行测试。")
        inferred = {"scope": "single_coder"}
        planning = preserve_analysis_dependency(inferred, request)
        self.assertEqual(planning["scope"], "multi_stage")
        self.assertIn("researcher", planning["required_roles"])
        self.assertEqual(planning["required_dependencies"], [
            {"upstream_role": "researcher", "downstream_role": "coder"}])
        self.assertFalse(planning["needs_research"])
        self.assertEqual(preserve_analysis_dependency(inferred, "实现快排，最后对比测试结果。")["scope"],
                         "single_coder")

    def test_explicit_single_coder_quicksort(self):
        task = Task('实现快排并写单测', Path('/tmp'), output_files=('sort.py',), planning={'scope':'single_coder'})
        self.assertEqual(len(parse_plan(short_plan(task), task.id, registry())), 2)

    def test_collaboration_overrides_single(self):
        for extra in ({'required_roles':['researcher']}, {'requires_separate_deliverables':True}, {'scope':'uncertain'}, {'needs_research':True}, {'required_dependencies':[{'upstream_role':'researcher','downstream_role':'coder'}]}):
            task = Task('Dijkstra', Path('/tmp'), output_files=('solution.py',), planning={'scope':'single_coder', **extra})
            self.assertIsNone(short_plan(task))

    def test_missing_researcher_rejected(self):
        task = Task('Dijkstra', Path('/tmp'), output_files=('solution.py',))
        nodes = parse_plan(short_plan(task), task.id, registry())
        with self.assertRaisesRegex(ValueError, '角色'):
            validate_collaboration(nodes, {'required_roles':['researcher']})
        with self.assertRaisesRegex(ValueError, '直接阶段依赖'):
            validate_collaboration(nodes, {'required_dependencies':[{'upstream_role':'researcher','downstream_role':'coder'}]})

    def test_no_permission_fields(self):
        with self.assertRaises(ValueError):
            validate_planning({'allowed_tools':['git_push']})

    def test_repair_reuses_contract_and_stops_before_execution(self):
        import json, tempfile
        from unittest.mock import Mock, patch
        from src.application import runs
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); (root/'tasks').mkdir()
            path=root/'tasks/task.json'
            path.write_text(json.dumps({'name':'compare','goal':'Researcher 比较负权算法再交给Coder', 'inputs':{},'outputs':['solution.py'],'validator':'agent','planning':{'scope':'multi_stage','required_roles':['researcher','coder','verifier']}}))
            client=Mock();client.complete.return_value='{"task":{}}'
            agent=Mock();agent.client=client
            with patch.object(runs,'PROJECT_ROOT',root), patch.object(runs,'load_settings',return_value=object()), patch.object(runs,'create_agent',return_value=agent), patch.object(runs,'run_tool_loop') as execute:
                result=runs.start_run(path)
            self.assertEqual(result['status'],'FAILED')
            execute.assert_not_called()
            self.assertEqual(client.complete.call_count,2)
            first=client.complete.call_args_list[0].args[0]
            repair=client.complete.call_args_list[1].args[0]
            self.assertEqual(first[0],repair[0])
            self.assertIn('subtasks',repair[-1]['content'])
            trace=json.loads((Path(result['workspace'])/'planning_trace.json').read_text())
            self.assertIn('实际顶层字段',trace[-1]['error'])
