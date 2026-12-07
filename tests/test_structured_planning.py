import unittest
from pathlib import Path
from src.orchestration.models import Task
from src.orchestration.planning import preserve_analysis_dependency, short_plan, validate_planning, validate_collaboration
from src.orchestration.scheduler import parse_plan
from tests.test_graph_performance import registry


class StructuredPlanningTests(unittest.TestCase):
    def test_planning_repair_requires_root_requirement_ledger_for_tracked_tasks(self):
        from src.application.runs import (
            _REQUIREMENT_LEDGER_ROOT_RULE,
            _planning_correction_message,
        )

        message = _planning_correction_message(
            "计划顶层字段错误",
            requirement_tracking=True,
            report_only=False,
        )

        self.assertIn("requirement_ledger", _REQUIREMENT_LEDGER_ROOT_RULE)
        self.assertIn("node-key restriction applies only", _REQUIREMENT_LEDGER_ROOT_RULE)
        self.assertIn("must include both requirement_ledger and subtasks", message)
        self.assertIn("不得输出 type、kind 或 task", message)
        self.assertIn("1至64项", message)
        self.assertIn("never quote generated task.goal", message)
        self.assertIn("do not invent ledger-only criteria", message)
        self.assertIn("add a measurable criterion to the relevant subtask and final verifier", message)

    def test_planning_repair_explains_untracked_criteria_and_source_quotes(self):
        from src.application.runs import _planning_correction_message

        missing_criterion = _planning_correction_message(
            "有未追踪的验收条件：All acceptance criteria verified",
            requirement_tracking=True,
            report_only=False,
        )
        self.assertIn("For every exact criterion listed in the validation error", missing_criterion)
        self.assertIn("do not relabel requirements stated in original_user_request as inference", missing_criterion)

        original_request = "Build a booking app for our team."
        invalid_quote = _planning_correction_message(
            "R1 的 source_quote 不是原始用户请求中的精确子串",
            requirement_tracking=True,
            report_only=False,
            user_request=original_request,
            clarifications=[{"question": "Hosting?", "answer": "a"}],
        )
        self.assertIn("copy their quote verbatim from original_user_request", invalid_quote)
        self.assertIn("do not reclassify a stated user requirement as inference", invalid_quote)
        self.assertIn(original_request, invalid_quote)
        self.assertIn("Exact clarification answers are [\"a\"]", invalid_quote)

        invalid_clarification_quote = _planning_correction_message(
            "R10 的 source_quote 不是用户澄清答复中的精确子串",
            requirement_tracking=True,
            report_only=False,
            user_request=original_request,
            clarifications=[{
                "question": "Should I deliver a proposal or the full publication package?",
                "answer": "b",
            }],
        )
        self.assertIn("Exact clarification answers are [\"b\"]", invalid_clarification_quote)
        self.assertIn("never quote the assistant's question, option descriptions", invalid_clarification_quote)
        self.assertIn("quote only that token", invalid_clarification_quote)
        self.assertIn("details supplied by the assistant's option text", invalid_clarification_quote)

        missing_direct_dependency = _planning_correction_message(
            "节点 channel_pack 的输入没有声明直接生产依赖：sources.md",
            requirement_tracking=False,
            report_only=False,
        )
        self.assertIn("list that producer's node ID directly", missing_direct_dependency)
        self.assertIn("A transitive/ancestor dependency is not sufficient", missing_direct_dependency)

        missing_assumption_flag = _planning_correction_message(
            "requirement_ledger 条目字段不正确；缺少=material_assumption",
            requirement_tracking=True,
            report_only=False,
        )
        self.assertIn("Add the required boolean material_assumption field to every ledger row", missing_assumption_flag)

        missing_outputs = _planning_correction_message(
            "子任务 S4 字段错误：缺少=[]；多余=[]；inputs 和 outputs 必须同时提供",
            requirement_tracking=True,
            report_only=False,
        )
        self.assertIn("the final verifier must explicitly include outputs: []", missing_outputs)

    def test_coder_action_budget_scales_with_declared_inputs_and_outputs(self):
        from src.application.runs import _coder_step_limit

        self.assertEqual(_coder_step_limit(1), 16)
        self.assertEqual(_coder_step_limit(5), 28)
        self.assertEqual(_coder_step_limit(5, {"web_search": 7, "fetch_url": 12}), 29)
        self.assertEqual(_coder_step_limit(2, input_count=8), 32)
        self.assertEqual(_coder_step_limit(2, {"web_search": 7, "fetch_url": 12}, input_count=8), 34)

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

    def test_declared_dependencies_prepare_environment_before_execution(self):
        import json
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch

        from src.application import runs
        from src.orchestration.checkpoints import CheckpointStore

        dependencies = {"runtime": ["flask==3.1.2"], "test": []}
        image = "sha256:" + "a" * 64

        def execute(task, agent, executor, *args, **kwargs):
            self.assertEqual(executor.runner.image, image)
            self.assertIn("flask==3.1.2", agent.history[0]["content"])
            (task.workspace / "app.py").write_text("pass", encoding="utf8")
            return {"status": "SUCCEEDED", "events": []}

        def review(task, client, evidence, **kwargs):
            self.assertEqual(kwargs["executor"].runner.image, image)
            self.assertIn("flask==3.1.2", evidence["execution_environment"])
            return {"success": True}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "task.json"
            path.write_text(json.dumps({
                "name": "trial", "goal": "Create an application", "inputs": {},
                "outputs": ["app.py"], "validator": "agent", "python_dependencies": dependencies,
                "planning": {"scope": "single_coder"},
            }), encoding="utf8")
            with patch.object(runs, "PROJECT_ROOT", root), patch.object(runs, "load_settings", return_value=object()), \
                 patch.object(runs, "create_agent", side_effect=lambda *args: SimpleNamespace(client=SimpleNamespace(complete=lambda _: None), history=[])), \
                 patch.object(runs, "prepare_image", return_value=image) as prepare, \
                 patch.object(runs, "run_tool_loop", side_effect=execute), \
                 patch.object(runs, "verify_with_agent", side_effect=review):
                result = runs.start_run(path)
            self.assertEqual(result["status"], "SUCCEEDED", result.get("error"))
            prepare.assert_called_once_with("python:3.13-slim", dependencies)
            saved = CheckpointStore(Path(result["workspace"]) / "checkpoint.sqlite").load()
            self.assertEqual(saved["metadata"]["python_image"], image)

    def test_runtime_files_are_reported_together_and_kept_in_acceptance(self):
        import json

        goal = "Generate dashboard.html with dashboard.py from JSON fixtures in a temporary directory."
        good = {"subtasks": [
            {"id": "build", "capability": "coder", "goal": goal, "dependencies": [],
             "inputs": [], "outputs": ["dashboard.py"], "acceptance_criteria": ["Generate dashboard.html"]},
            {"id": "review", "capability": "verifier", "goal": "Run the generator in a temporary directory",
             "dependencies": ["build"], "inputs": ["dashboard.py"], "outputs": [],
             "acceptance_criteria": ["Inspect generated dashboard.html"]},
        ]}
        bad = json.loads(json.dumps(good))
        bad["subtasks"][0]["outputs"].extend(["sample_bookings.json", "booking_rows.csv"])
        bad["subtasks"][1]["inputs"].append("booking_rows.csv")
        with self.assertRaisesRegex(ValueError, r"booking_rows[.]csv, sample_bookings[.]json"):
            parse_plan(json.dumps(bad), "test", registry())
        nodes = parse_plan(json.dumps(good), "test", registry())
        self.assertEqual(nodes[0].output_files, ("dashboard.py",))
        self.assertIn("Inspect generated dashboard.html", nodes[1].acceptance_criteria)

    def test_scoped_plan_error_identifies_missing_output_array(self):
        import json

        plan = {"subtasks": [
            {"id": "build", "capability": "coder", "goal": "Build", "dependencies": [],
             "inputs": [], "outputs": ["app.py"], "acceptance_criteria": ["Build works"]},
            {"id": "verify", "capability": "verifier", "goal": "Verify", "dependencies": ["build"],
             "inputs": ["app.py"], "acceptance_criteria": ["App works"]},
        ]}
        with self.assertRaisesRegex(ValueError, "子任务 verify 字段错误.*inputs 和 outputs 必须同时提供"):
            parse_plan(json.dumps(plan), "test", registry())

    def test_user_guide_is_added_to_qa_and_final_delivery(self):
        import json
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch

        from src.application import runs
        from src.orchestration.checkpoints import CheckpointStore

        plan = json.dumps({"user_deliverables": ["DASHBOARD_USAGE.md"], "subtasks": [
            {"id": "build", "capability": "coder", "goal": "Build dashboard", "dependencies": [],
             "inputs": [], "outputs": ["dashboard.py"], "acceptance_criteria": ["Creates dashboard"]},
            {"id": "release", "capability": "coder", "goal": "Write the user guide",
             "dependencies": ["build"], "inputs": ["dashboard.py"],
             "outputs": ["DASHBOARD_USAGE.md", "internal_notes.md"], "acceptance_criteria": ["Explains usage"]},
            {"id": "verify", "capability": "verifier", "goal": "Verify",
             "dependencies": ["build", "release"], "inputs": ["dashboard.py"],
             "outputs": [], "acceptance_criteria": ["Check behavior"]},
        ]})

        class Client:
            def complete(self, messages):
                if "subtasks" in messages[0]["content"]:
                    return plan
                return '{"name":"accept_task","arguments":{}}'

        def write(task, *args, **kwargs):
            for path in task.output_files:
                (task.workspace / path).write_text(repr("verified example") if path.endswith(".py") else "verified example", encoding="utf8")
            return {"status": "SUCCEEDED", "events": []}

        def review(task, *args, **kwargs):
            if "dashboard.py" in task.output_files and "DASHBOARD_USAGE.md" in task.output_files:
                self.assertTrue((task.workspace / "DASHBOARD_USAGE.md").is_file())
                self.assertFalse((task.workspace / "internal_notes.md").is_file())
            return {"success": True}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "task.json"
            path.write_text(json.dumps({
                "name": "dashboard", "goal": "Create a dashboard", "inputs": {},
                "outputs": ["dashboard.py"], "validator": "agent",
            }), encoding="utf8")
            with patch.object(runs, "PROJECT_ROOT", root), patch.object(runs, "load_settings", return_value=object()), \
                 patch.object(runs, "create_agent", side_effect=lambda *args: SimpleNamespace(client=Client(), history=[])), \
                 patch.object(runs, "run_tool_loop", side_effect=write), \
                 patch.object(runs, "verify_with_agent", side_effect=review):
                result = runs.start_run(path, max_workers=1)
            self.assertEqual(result["status"], "SUCCEEDED", result.get("error"))
            workspace = Path(result["workspace"])
            saved = CheckpointStore(workspace / "checkpoint.sqlite").load()
            self.assertEqual(saved["metadata"]["task"]["output_files"], ["dashboard.py", "DASHBOARD_USAGE.md"])
            self.assertIn("DASHBOARD_USAGE.md", result["results"]["verify"]["verified_artifacts"])
            self.assertTrue((workspace / "DASHBOARD_USAGE.md").is_file())
            self.assertFalse((workspace / "internal_notes.md").exists())

    def test_source_count_must_come_from_request_and_drives_fetch_budget(self):
        from src.orchestration.source_policy import original_request, research_limits, validate_source_counts

        plain = "Investigate the evidence and write a fact-check article."
        generated = "The article must cite at least 8 credible sources."
        with self.assertRaisesRegex(ValueError, "numerical source requirement"):
            validate_source_counts(generated, plain)
        embedded = generated + "\nOriginal group message: " + plain
        self.assertEqual(original_request(embedded), plain)
        self.assertEqual(research_limits(embedded)["fetch_url"], 5)
        explicit = "请至少引用8个可信来源。"
        validate_source_counts(generated, explicit)
        self.assertGreater(research_limits(explicit)["fetch_url"], 8)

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

    def test_repair_reports_node_schema_and_both_bad_quotes_in_one_request(self):
        import json
        import tempfile
        from unittest.mock import Mock, patch
        from src.application import runs

        plan = {
            "subtasks": [
                {"id": "write", "goal": "Write the fact-check", "capability": "coder",
                 "dependencies": [], "inputs": [], "outputs": ["report.md"],
                 "acceptance_criteria": ["Evaluate the claim."], "material_assumption": False},
                {"id": "qa", "goal": "Check the fact-check", "capability": "verifier",
                 "dependencies": [], "inputs": ["report.md"], "outputs": [],
                 "acceptance_criteria": ["Check the evidence."]},
            ],
            "requirement_ledger": [
                {"id": identity, "requirement": "Evaluate the claim.", "origin": "user_request",
                 "source_quote": quote, "critical": True, "material_assumption": False,
                 "acceptance_criteria": ["Evaluate the claim."]}
                for identity, quote in (("R10", "Write a Markdown article"),
                                        ("R11", "The headline is misleading"))
            ],
        }
        client = Mock()
        client.complete.return_value = json.dumps(plan)
        agent = Mock(client=client)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "task.json"
            path.write_text(json.dumps({
                "name": "fact_check", "goal": "Fact-check the headline using mock evidence.",
                "original_user_request": "Fact-check the headline using mock evidence.",
                "inputs": {}, "outputs": ["report.md"], "validator": "agent",
                "requirement_tracking": True,
            }), encoding="utf-8")
            with patch.object(runs, "PROJECT_ROOT", root), \
                 patch.object(runs, "load_settings", return_value=object()), \
                 patch.object(runs, "create_agent", return_value=agent), \
                 patch.object(runs, "run_tool_loop") as execute:
                result = runs.start_run(path)

            self.assertEqual(result["status"], "FAILED")
            execute.assert_not_called()
            self.assertEqual(client.complete.call_count, 4)
            retry_feedback = client.complete.call_args_list[1].args[0][-1]["content"]
            trace = json.loads((Path(result["workspace"]) / "planning_trace.json").read_text())
            for error in ("多余=['material_assumption']", "R10 的 source_quote", "R11 的 source_quote",
                          "最终Verifier必须依赖全部其他任务", "输入没有声明直接生产依赖：report.md"):
                self.assertIn(error, retry_feedback)
                self.assertTrue(any(error in item for item in trace[0]["errors"]), error)
