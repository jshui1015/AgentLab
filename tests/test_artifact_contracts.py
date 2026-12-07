import json
import tempfile
import unittest
from pathlib import Path

from src.orchestration.artifacts import artifact_paths, collect_inputs, complete_planned_inputs, validate_contracts
from src.orchestration.models import AgentProfile, Task
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import parse_plan
from src.tools.files import FileTools


def node(id, role, dependencies, inputs, outputs):
    return dict(id=id, goal=id, capability=role, dependencies=dependencies,
                inputs=inputs, outputs=outputs, acceptance_criteria=["correct"])


class ArtifactContractTests(unittest.TestCase):
    def setUp(self):
        self.registry = AgentRegistry()
        for role in ("coder", "verifier"):
            self.registry.register(AgentProfile(role, role, (role,)))
        self.plan = [node("impl", "coder", [], [], ["heap.py"]),
                     node("tests", "coder", ["impl"], ["heap.py"], ["test_heap.py"]),
                     node("review", "verifier", ["impl", "tests"], ["heap.py", "test_heap.py"], [])]

    def parse(self):
        return parse_plan(json.dumps({"subtasks": self.plan}), "task", self.registry)

    def test_artifact_paths_reject_directories_with_actionable_guidance(self):
        with self.assertRaisesRegex(ValueError, "不能是目录"):
            artifact_paths(["app/"])

    def test_artifact_paths_are_portable_and_reject_windows_device_names(self):
        self.assertEqual(artifact_paths(["app.py"]), ("app.py",))
        with self.assertRaisesRegex(ValueError, "无效的子任务文件路径"):
            artifact_paths(["CON.txt"])

    def test_browser_assets_survive_task_loading_and_publishing(self):
        from src.orchestration.tasks import load_task_definition
        from src.sandbox.workspace import WorkspaceManager

        assets = {"static/style.css": "body { color: blue; }\n",
                  "static/app.js": "document.body.dataset.ready = 'true';\n"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            task_path = root / "task.json"
            task_path.write_text(json.dumps({"name": "web", "goal": "Build an app",
                "inputs": {}, "outputs": ["app.py", *assets], "validator": "agent"}), encoding="utf-8")
            task = load_task_definition(task_path, root)
            self.assertEqual(artifact_paths(task.outputs), task.outputs)
            manager = WorkspaceManager(root / "workspaces")
            paths = manager.open_workspace("task", "web", 1, "coder")
            for name, content in assets.items():
                self.assertTrue(FileTools(paths.work).write_file(name, content).success)
            published = manager.publish_artifacts(paths, assets)
            self.assertEqual({item.relative_path for item in published}, set(assets))
            for name, content in assets.items():
                self.assertEqual(FileTools(paths.published).read_file(name).output, content)
        with self.assertRaisesRegex(ValueError, "static 目录"):
            artifact_paths(["app.js"])

    def test_handoff_uses_current_result_and_never_falls_back_to_stale_output(self):
        impl, tests, review = self.parse()
        with tempfile.TemporaryDirectory() as folder:
            task = Task("heap", Path(folder), output_files=("heap.py", "test_heap.py"))
            validate_contracts(task, (impl, tests, review), review)
            files = FileTools(task.workspace)
            files.write_file("heap.py", "stale")
            self.assertEqual(collect_inputs(tests, files, {"impl": {"artifacts": {"heap.py": "new"}}}, ()),
                             {"heap.py": "new"})
            with self.assertRaises(ValueError):
                collect_inputs(tests, files, {"impl": {}}, ())

    def test_duplicate_producer_and_missing_direct_dependency_are_rejected(self):
        task = Task("heap", Path("unused"), output_files=("heap.py", "test_heap.py"))
        self.plan[1]["outputs"].append("HEAP.py")
        nodes = self.parse()
        with self.assertRaisesRegex(ValueError, "一个节点"):
            validate_contracts(task, nodes, nodes[-1])
        self.plan[1]["outputs"].pop()
        self.plan[-1]["dependencies"].remove("impl")
        nodes = self.parse()
        with self.assertRaisesRegex(ValueError, "直接生产依赖"):
            validate_contracts(task, nodes, nodes[-1])

    def test_documentation_node_must_declare_direct_implementation_inputs(self):
        outputs = ["app.py", "models.py", "analytics.py", "templates/dashboard.html"]
        self.plan = [
            node("impl", "coder", [], [], outputs),
            {**node("docs", "coder", ["impl"], ["app.py"], ["README.md"]),
             "goal": "Document dashboard usage and implementation notes"},
            node("review", "verifier", ["impl", "docs"], [*outputs, "README.md"], []),
        ]
        nodes = self.parse()
        task = Task("dashboard", Path("unused"), output_files=(*outputs, "README.md"))
        with self.assertRaisesRegex(ValueError, "必须将直接依赖的实现产物列为 inputs.*analytics.py"):
            validate_contracts(task, nodes, nodes[-1])

        complete_planned_inputs(nodes, coder_ids={"coder"})
        validate_contracts(task, nodes, nodes[-1])

    def test_web_consumer_receives_companion_modules_from_its_producer(self):
        self.plan = [
            node("api", "coder", [], [], ["app.py", "models.py", "tests/test_api.py"]),
            node("independent", "coder", [], [], ["private_module.py"]),
            node("ui", "coder", ["api", "independent"], ["app.py"], ["templates/dashboard.html"]),
            node("review", "verifier", ["api", "independent", "ui"],
                 ["app.py", "models.py", "templates/dashboard.html"], []),
        ]
        nodes = self.parse()
        complete_planned_inputs(nodes, coder_ids={"coder"})
        self.assertEqual(nodes[2].input_files, ("app.py", "models.py"))
        task = Task("Dashboard", Path("unused"),
                    output_files=("app.py", "models.py", "templates/dashboard.html"))
        validate_contracts(task, nodes, nodes[-1])

    def test_app_test_node_receives_templates_static_assets_and_modules(self):
        app = ["app.py", "models.py", "templates/index.html", "static/style.css"]
        self.plan = [
            node("impl", "coder", [], [], app),
            node("tests", "coder", ["impl"], ["app.py"], ["test_app.py"]),
            node("review", "verifier", ["impl", "tests"], [*app, "test_app.py"], []),
        ]
        nodes = self.parse()
        complete_planned_inputs(nodes, coder_ids={"coder"})
        self.assertEqual(set(nodes[1].input_files), set(app))

    def test_inherited_template_must_be_available_to_its_producer(self):
        template = "templates/book.html"
        prior = "previous/" + template
        self.plan = [
            node("impl", "coder", [], [], ["app.py", template]),
            node("review", "verifier", ["impl"], [prior, "app.py", template], []),
        ]
        task = Task("Extend app", Path("unused"), input_files=(prior,), output_files=("app.py", template))
        nodes = self.parse()
        with self.assertRaisesRegex(ValueError, "必须声明继承的模板或静态资源输入"):
            validate_contracts(task, nodes, nodes[-1])
        self.plan[0]["inputs"].append(prior)
        nodes = self.parse()
        validate_contracts(task, nodes, nodes[-1])

    def test_documentation_node_receives_delivered_test_suite(self):
        app_outputs = ["app.py", "models.py", "templates/index.html"]
        self.plan = [
            node("impl", "coder", [], [], app_outputs),
            node("tests", "coder", ["impl"], app_outputs, ["test_dashboard.py"]),
            {**node("docs", "coder", ["impl", "tests"], app_outputs, ["README.md"]),
             "goal": "Document dashboard usage"},
            node("review", "verifier", ["impl", "tests", "docs"],
                 [*app_outputs, "test_dashboard.py", "README.md"], []),
        ]
        nodes = self.parse()
        task = Task("dashboard", Path("unused"),
                    output_files=(*app_outputs, "test_dashboard.py", "README.md"))
        with self.assertRaisesRegex(ValueError, "test_dashboard.py"):
            validate_contracts(task, nodes, nodes[-1])
        from src.orchestration.artifacts import complete_planned_inputs
        complete_planned_inputs(nodes,coder_ids={'coder'})
        self.assertIn('test_dashboard.py',nodes[2].input_files)
        validate_contracts(task,nodes,nodes[-1])


    def test_evidence_only_plan_cannot_cover_newsroom_deliverables(self):
        task = Task("Publish a cross-channel news report", Path("unused"),
                    output_files=("news_report.md", "channel_pack.txt", "sources.md"))
        self.plan = [node("research", "coder", [], [], ["sources.md"]),
                     node("review", "verifier", ["research"], ["sources.md"], [])]
        nodes = self.parse()
        with self.assertRaises(ValueError):
            validate_contracts(task, nodes, nodes[-1])

        self.plan.insert(1, node("publication", "coder", ["research"], ["sources.md"],
                                 ["news_report.md", "channel_pack.txt"]))
        self.plan[-1]["dependencies"].append("publication")
        self.plan[-1]["inputs"].extend(["news_report.md", "channel_pack.txt"])
        nodes = self.parse()
        validate_contracts(task, nodes, nodes[-1])


class VerificationCompanionHandoffTests(unittest.TestCase):
 def test_verify_named_script_receives_all_backend_companion_assets(self):
  registry=AgentRegistry()
  for role in ('coder','verifier'):registry.register(AgentProfile(role,role,(role,)))
  rows=[node('impl','coder',[],[],['app.py','db.py','templates/index.html','static/style.css']),
        node('verify','coder',['impl'],['app.py','db.py'],['verify.py']),
        node('final','verifier',['impl','verify'],['app.py','db.py','templates/index.html','static/style.css','verify.py'],[])]
  nodes=parse_plan(json.dumps({'subtasks':rows}),'task',registry)
  complete_planned_inputs(nodes,coder_ids={'coder'})
  self.assertIn('templates/index.html',nodes[1].input_files)
  self.assertIn('static/style.css',nodes[1].input_files)
  from src.sandbox.execution_snapshot import is_test_entry
  for name in ['verify.py','verify_booking.py','booking_test.py','tests/custom.py']:self.assertTrue(is_test_entry(name))
  self.assertFalse(is_test_entry('app.py'))


class ApplicationPackageClosureTests(unittest.TestCase):
 def test_planned_web_companions_are_delivered_but_tests_are_not(self):
  from src.orchestration.artifacts import complete_application_deliverables
  registry=AgentRegistry()
  for role in ('coder','verifier'):registry.register(AgentProfile(role,role,(role,)))
  nodes=parse_plan(json.dumps({'subtasks':[node('impl','coder',[],[],['app.py','models.py','templates/dashboard.html','static/dashboard.js','test_dashboard.py'])]}),'task',registry)
  task=Task('Extend app',Path('.'),output_files=('app.py','README.md'))
  outputs=complete_application_deliverables(task,nodes,coder_ids={'coder'})
  self.assertTrue({'app.py','models.py','templates/dashboard.html','static/dashboard.js','README.md'}<=set(outputs))
  self.assertNotIn('test_dashboard.py',outputs)
  report=Task('Report',Path('.'),output_files=('proposal.md',))
  self.assertEqual(complete_application_deliverables(report,nodes,coder_ids={'coder'}),report.output_files)
