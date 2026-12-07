import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.application import runs
from src.llm.scripted import ScriptedClient
from src.orchestration.checkpoints import CheckpointStore, RecoveryRequired


class ApplicationRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root_patch = patch.object(runs, "PROJECT_ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        (self.root / "tasks").mkdir()
        self.task_path = self.root / "tasks" / "example.json"
        self.task_path.write_text(json.dumps({"name": "example", "goal": "write a report",
            "inputs": {}, "outputs": ["report.md"], "validator": "agent"}))
        self.plan = json.dumps({"subtasks": [
            {"id": "code", "goal": "write", "capability": "coder", "dependencies": [],
             "inputs": [], "outputs": ["report.md"], "acceptance_criteria": ["nonempty"]},
            {"id": "review", "goal": "review", "capability": "verifier", "dependencies": ["code"],
             "inputs": ["report.md"], "outputs": [], "acceptance_criteria": ["correct"]}]})

    def runtime(self, resume=False, reject_once=False, *, output="report.md", review_calls=None):
        accept = '{"name":"accept_task","arguments":{}}'
        agents = [SimpleNamespace(client=ScriptedClient(responses), history=[]) for responses in (
            [] if resume else [self.plan], [], [accept] * 3, [accept] * 3)]
        def create(*args):
            return agents.pop(0) if agents else SimpleNamespace(client=ScriptedClient([]), history=[])
        def execute(task, *args, **kwargs):
            (task.workspace / output).write_text(repr("verified report") if output.endswith(".py") else "verified report")
            return {"status": "SUCCEEDED", "events": []}
        reviews = 0
        def verify(*args, **kwargs):
            nonlocal reviews
            reviews += 1
            if review_calls is not None:
                review_calls.append(kwargs["executor"].execution_phase)
            passed = not reject_once or reviews != 2  # First final review fails.
            return {"success": passed, "revision_required": not passed, "feedback": "review"}
        stack = contextlib.ExitStack()
        stack.enter_context(patch.object(runs, "load_settings", return_value=object()))
        stack.enter_context(patch.object(runs, "create_agent", side_effect=create))
        stack.enter_context(patch.object(runs, "run_tool_loop", side_effect=execute))
        stack.enter_context(patch.object(runs, "verify_with_agent", side_effect=verify))
        return stack

    def test_scenario_roles_bind_plan_negotiation_and_tool_permissions(self):
        roles = {actor: {"role": role, "title": actor.title(), "prompt": f"Assigned duties for {actor}"}
                 for actor, role in [("lead", "supervisor"), ("dev", "coder"),
                                     ("release", "coder"), ("qa", "verifier")]}
        roles["dev"]["tools"] = ["write_file", "run_python"]
        roles["release"]["tools"] = ["write_file", "git_push"]
        rows = json.loads(self.plan)["subtasks"]
        rows[0]["capability"] = "dev"
        rows[1]["capability"] = "qa"
        rows[1]["dependencies"].append("release_notes")
        rows.insert(1, {"id": "release_notes", "goal": "write notes", "capability": "release",
                        "dependencies": ["code"], "inputs": ["report.md"], "outputs": ["notes.md"],
                        "acceptance_criteria": ["nonempty"]})
        accept = '{"name":"accept_task","arguments":{}}'
        agents = [SimpleNamespace(client=ScriptedClient(responses), history=[]) for responses in
                  ([json.dumps({"subtasks": rows})], [accept], [accept], [accept])]
        calls = {}

        def create(*args):
            return agents.pop(0) if agents else SimpleNamespace(client=ScriptedClient([]), history=[])

        def execute(task, agent, executor, context, **kwargs):
            calls[context.agent_id] = executor.allowed_tools
            self.assertIn("Assigned duties for " + context.agent_id, agent.history[-1]["content"])
            for name in task.output_files:
                (task.workspace / name).write_text("verified text")
            return {"status": "SUCCEEDED", "events": []}

        def verify(task, client, evidence, **kwargs):
            self.assertEqual(kwargs["context"].agent_id, "qa")
            self.assertIn("Assigned duties for qa", evidence["scenario_role"])
            return {"success": True}

        with patch.object(runs, "load_settings", return_value=object()), \
             patch.object(runs, "create_agent", side_effect=create), \
             patch.object(runs, "run_tool_loop", side_effect=execute), \
             patch.object(runs, "verify_with_agent", side_effect=verify):
            result = runs.start_run(self.task_path, scenario_roles=roles, max_workers=1)
        self.assertEqual(result["status"], "SUCCEEDED", result)
        self.assertEqual([node["assigned_agent_id"] for node in result["subtasks"]], ["dev", "release", "qa"])
        self.assertIn("run_python", calls["dev"])
        self.assertNotIn("git_push", calls["dev"])
        self.assertIn("git_push", calls["release"])
        saved = runs.read_run_checkpoint(result["run_id"])
        messages = saved["negotiation"]["router"]["messages"]
        self.assertEqual({m["sender_id"] for m in messages}, set(roles))
        self.assertEqual(saved["metadata"]["scenario_roles"], roles)

    def test_single_coder_python_uses_final_review_only(self):
        self.plan = self.plan.replace("report.md", "solution.py")
        self.task_path.write_text(json.dumps({"name": "example", "goal": "write code",
            "inputs": {}, "outputs": ["solution.py"], "validator": "agent"}))
        reviews = []
        with patch.dict("os.environ", {"AGENTLAB_PYTHON_APPROVAL": "risk"}):
            with self.runtime(output="solution.py", review_calls=reviews):
                result = runs.start_run(self.task_path)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(reviews, ["final_verifier"])

    def test_start_publishes_artifacts_and_returns_serializable_metrics(self):
        output = io.StringIO()
        with self.runtime(), contextlib.redirect_stdout(output):
            result = runs.start_run("tasks/example.json")
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["results"]["code"]["published_artifacts"][0]["subtask_id"], "code")
        self.assertEqual((Path(result["workspace"]) / "report.md").read_text(), "verified report")
        snapshot = runs.get_run_status(result["run_id"])
        self.assertEqual(snapshot["source"], "checkpoint")
        self.assertEqual(snapshot["status"], "SUCCEEDED")
        metrics = runs.get_run_metrics(result["run_id"])
        self.assertEqual(metrics["node_status_counts"], {"SUCCEEDED": 2})
        self.assertEqual(metrics["execution_count"], 2)
        self.assertEqual(metrics["revision_count"], 0)
        self.assertGreaterEqual(metrics["active_elapsed_seconds"], 0)
        self.assertEqual(metrics["cumulative_elapsed_seconds"], metrics["active_elapsed_seconds"])
        json.dumps([result, snapshot, metrics])

    def test_revision_attempts_are_not_double_counted_from_history(self):
        with self.runtime(reject_once=True):
            result = runs.start_run(self.task_path)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(len(result["invalidated_results"]), 2)
        metrics = runs.get_run_metrics(result["run_id"])
        self.assertEqual(metrics["revision_count"], 1)
        self.assertEqual(metrics["node_count"], 2)
        self.assertEqual(metrics["execution_count"], 4)
        self.assertEqual(metrics["node_execution_counts"], {"code": 2, "review": 2})

    def test_resume_keeps_finished_node_and_does_not_replan(self):
        original = CheckpointStore.save
        def stop(store, payload):
            original(store, payload)
            if payload["phase"] == "safe" and "code" in payload["results"] and "review" not in payload["results"]:
                raise KeyboardInterrupt()
        with self.runtime(), patch.object(CheckpointStore, "save", stop):
            with self.assertRaises(KeyboardInterrupt):
                runs.start_run(self.task_path)
        run_id = next((self.root / "runs").iterdir()).name
        self.assertEqual(runs.get_run_status(run_id)["status"], "RUNNING")
        with self.runtime(resume=True), patch.object(runs, "run_tool_loop", side_effect=AssertionError("replayed coder")):
            result = runs.resume_run(run_id)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(runs.get_run_metrics(run_id)["execution_count"], 2)

    def test_dashboard_behavior_failure_overrides_model_approval(self):
        raw = json.loads(self.task_path.read_text())
        raw.update(goal="Generate offline booking dashboard", outputs=["dashboard.py"],
                   behavior_check="booking_dashboard")
        self.task_path.write_text(json.dumps(raw))
        self.plan = self.plan.replace("report.md", "dashboard.py")
        with self.runtime(output="dashboard.py"), patch(
            "src.evaluation.dashboard_behavior.check_dashboard",
            return_value={"success": False, "feedback": "Date controls did not update charts"},
        ) as behavior:
            result = runs.start_run(self.task_path, max_revisions=0)
        behavior.assert_called_once_with(repr("verified report"))
        self.assertEqual(result["status"], "FAILED")
        self.assertFalse((Path(result["workspace"]) / "dashboard.py").exists())
        self.assertIn("Date controls", result["results"]["review"]["feedback"])

    def test_successful_verifier_cannot_publish_an_empty_deliverable(self):
        def verify(task, client, evidence, **options):
            if options["executor"].execution_phase == "final_verifier":
                (task.workspace / "report.md").write_text("  \n")
            return {"success": True}

        with self.runtime(), patch.object(runs, "verify_with_agent", side_effect=verify):
            result = runs.start_run(self.task_path)
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("Required deliverables are missing or empty: report.md", result["error"])
        self.assertFalse((Path(result["workspace"]) / "report.md").exists())

    def test_publication_failure_is_finished_once_and_preserved_on_resume(self):
        original = runs.write_text
        def publish(workspace, contents):
            if Path(workspace).parent == self.root / "runs":
                raise OSError("publication failed")
            return original(workspace, contents)
        with self.runtime(), patch.object(runs, "write_text", side_effect=publish):
            result = runs.start_run(self.task_path)
        self.assertEqual(result["status"], "FAILED")
        initial = runs.get_run_metrics(result["run_id"])
        self.assertEqual(initial["status"], "FAILED")
        with self.runtime(resume=True):
            repeated = runs.resume_run(result["run_id"])
        self.assertEqual(repeated["status"], "FAILED")
        after = runs.get_run_metrics(result["run_id"])
        for field in ("total_elapsed_seconds", "active_elapsed_seconds", "human_wait_elapsed_seconds", "execution_count"):
            self.assertEqual(initial[field], after[field])
        saved = CheckpointStore(Path(result["workspace"]) / "checkpoint.sqlite").load()
        self.assertEqual(sum(e["event_type"] == "task.finished" for e in saved["run_events"]), 1)

    def test_unsafe_checkpoint_overrides_old_graph_and_is_not_replayed(self):
        with self.runtime():
            result = runs.start_run(self.task_path)
        run_id = result["run_id"]
        workspace = Path(result["workspace"])
        graph_before = (workspace / "graph.json").read_bytes()
        store = CheckpointStore(workspace / "checkpoint.sqlite")
        saved = store.load()
        saved["phase"] = "handler:code"
        saved["nodes"][0]["status"] = "RUNNING"
        saved["nodes"][0]["attempt_count"] = 2
        store.save(saved)
        snapshot = runs.get_run_status(run_id)
        self.assertEqual(snapshot["status"], "RUNNING")
        self.assertTrue(snapshot["requires_review"])
        self.assertFalse(snapshot["can_resume"])
        self.assertIsNone(snapshot["process_elapsed_seconds"])
        with self.runtime(), patch.object(runs, "_execute") as execute:
            with self.assertRaises(RecoveryRequired):
                runs.resume_run(run_id)
            execute.assert_not_called()
        self.assertEqual((workspace / "graph.json").read_bytes(), graph_before)

    def test_graph_only_failure_and_read_only_queries(self):
        run_id = "a" * 32
        workspace = self.root / "runs" / run_id
        workspace.mkdir(parents=True)
        (workspace / "graph.json").write_text(json.dumps({"task_id": run_id,
            "status": "FAILED", "error": "planning failed", "elapsed": 1.2}))
        with patch.object(runs, "create_agent", side_effect=AssertionError("model called")):
            status = runs.get_run_status(run_id)
            metrics = runs.get_run_metrics(run_id)
        self.assertEqual(status["error"], "planning failed")
        self.assertEqual(metrics["node_count"], 0)
        self.assertEqual(metrics["process_elapsed_seconds"], 1.2)
        self.assertFalse((workspace / "checkpoint.sqlite").exists())
        with self.assertRaises(ValueError):
            runs.resume_run(run_id)
        self.assertFalse((workspace / "checkpoint.sqlite").exists())

    def test_cancelled_and_rejected_nodes_remain_in_metrics(self):
        run_id = "b" * 32
        workspace = self.root / "runs" / run_id
        workspace.mkdir(parents=True)
        (workspace / "graph.json").write_text(json.dumps({"task_id": run_id, "status": "FAILED",
            "subtasks": [{"id": "rejected", "status": "FAILED", "attempt_count": 0},
                         {"id": "dependent", "status": "CANCELLED", "attempt_count": 0},
                         {"id": "independent", "status": "SUCCEEDED", "attempt_count": 1}]}))
        metrics = runs.get_run_metrics(run_id)
        self.assertEqual(metrics["node_count"], 3)
        self.assertEqual(metrics["execution_count"], 1)
        self.assertEqual(metrics["node_status_counts"], {"FAILED": 1, "CANCELLED": 1, "SUCCEEDED": 1})

    def test_invalid_ids_budgets_and_missing_runs_fail_without_creating_runs(self):
        for run_id in ("../outside", "", "A" * 32, None):
            with self.assertRaises(ValueError):
                runs.get_run_status(run_id)
        with self.assertRaises(FileNotFoundError):
            runs.get_run_status("f" * 32)
        for budget in (-1, 4, True, "1"):
            with self.assertRaises(ValueError):
                runs.start_run(self.task_path, budget)
        self.assertFalse((self.root / "runs").exists())

    def test_missing_and_corrupt_snapshots_are_explicit_errors(self):
        workspace = self.root / "runs" / ("c" * 32)
        store = CheckpointStore(workspace / "checkpoint.sqlite")
        with self.assertRaisesRegex(ValueError, "尚无可查询快照"):
            runs.get_run_status(workspace.name)
        (workspace / "graph.json").write_text("not JSON")
        with self.assertRaisesRegex(ValueError, "无法读取 graph.json"):
            runs.get_run_status(workspace.name)
        (workspace / "graph.json").unlink()
        store.save({"task_id": "wrong"})
        with self.assertRaisesRegex(ValueError, "不匹配"):
            runs.get_run_status(workspace.name)

    def test_resume_lock_refuses_another_writer(self):
        with self.runtime():
            result = runs.start_run(self.task_path)
        store = CheckpointStore(Path(result["workspace"]) / "checkpoint.sqlite")
        with store.lease(), self.runtime():
            with self.assertRaisesRegex(ValueError, "另一个进程"):
                runs.resume_run(result["run_id"])


class GraphCliTests(unittest.TestCase):
    def test_start_and_resume_call_application_in_process(self):
        from src.cli import graph
        result = {"run_id": "d" * 32, "workspace": "/example", "status": "SUCCEEDED"}
        with patch("sys.argv", ["graph", "--task", "tasks/example.json", "--max-revisions", "2"]), \
                patch.object(graph, "start_run", return_value=result) as start, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(graph.main(), 0)
            start.assert_called_once_with(Path("tasks/example.json"), max_revisions=2)
        with patch("sys.argv", ["graph", "--resume", result["run_id"]]), \
                patch.object(graph, "resume_run", return_value=result) as resume, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(graph.main(), 0)
            resume.assert_called_once_with(result["run_id"])

    def test_failure_returns_nonzero_exit_status(self):
        from src.cli import graph
        result = {"run_id": "d" * 32, "workspace": "/example", "status": "FAILED", "error": "bad plan"}
        with patch("sys.argv", ["graph"]), \
                patch.object(graph, "start_run", return_value=result), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(graph.main(), 1)


class PersistedCompletedDependenciesTests(unittest.TestCase):
 setUp=ApplicationRunTests.setUp
 runtime=ApplicationRunTests.runtime
 def test_completed_doc_test_dependency_survives_saved_plan(self):
  self.task_path.write_text(json.dumps({'name':'web','goal':'Build a tool','inputs':{},'outputs':['app.py','README.md'],'validator':'agent'}))
  self.plan=json.dumps({'subtasks':[
   {'id':'impl','goal':'Build','capability':'coder','dependencies':[],'inputs':[],'outputs':['app.py'],'acceptance_criteria':['works']},
   {'id':'tests','goal':'Test','capability':'coder','dependencies':['impl'],'inputs':['app.py'],'outputs':['test_app.py'],'acceptance_criteria':['works']},
   {'id':'docs','goal':'Document README usage','capability':'coder','dependencies':['impl'],'inputs':['app.py'],'outputs':['README.md'],'acceptance_criteria':['Document tests']},
   {'id':'review','goal':'Review','capability':'verifier','dependencies':['impl','tests','docs'],'inputs':['app.py','test_app.py','README.md'],'outputs':[],'acceptance_criteria':['correct']}]})
  def execute(task,*args,**kwargs):
   for name in task.output_files:(task.workspace/name).write_text('value=1' if name.endswith('.py') else 'Usage guide')
   return {'status':'SUCCEEDED','events':[]}
  with self.runtime(),patch.object(runs,'run_tool_loop',side_effect=execute):result=runs.start_run(self.task_path)
  self.assertEqual(result['status'],'SUCCEEDED',result)
  saved=runs.read_run_checkpoint(result['run_id']);plan=json.loads(saved['plan'])
  doc=next(n for n in plan['subtasks'] if n['id']=='docs')
  self.assertIn('tests',doc['dependencies'])
  self.assertIn('test_app.py',doc['inputs'])
  self.assertEqual(set(doc['dependencies']),set(next(n for n in saved['nodes'] if n['id']=='docs')['dependencies']))


 def test_planned_runtime_assets_reach_actual_final_package(self):
  self.task_path.write_text(json.dumps({'name':'app','goal':'Build web app','inputs':{},'outputs':['app.py'],'validator':'agent'}))
  self.plan=json.dumps({'subtasks':[
   {'id':'impl','goal':'Build web app','capability':'coder','dependencies':[],'inputs':[],'outputs':['app.py','templates/index.html','static/app.js','test_app.py'],'acceptance_criteria':['works']},
   {'id':'review','goal':'Review','capability':'verifier','dependencies':['impl'],'inputs':['app.py'],'outputs':[],'acceptance_criteria':['correct']}]})
  def execute(task,*args,**kwargs):
   for name in task.output_files:
    p=task.workspace/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('value=1' if name.endswith('.py') else 'asset content')
   return {'status':'SUCCEEDED','events':[]}
  with self.runtime(),patch.object(runs,'run_tool_loop',side_effect=execute):result=runs.start_run(self.task_path)
  self.assertEqual(result['status'],'SUCCEEDED',result)
  self.assertEqual(set(result['output_files']),{'app.py','templates/index.html','static/app.js'})
  for name in result['output_files']:self.assertTrue((Path(result['workspace'])/name).is_file())
  self.assertFalse((Path(result['workspace'])/'test_app.py').exists())
  saved=runs.read_run_checkpoint(result['run_id'])
  self.assertEqual(set(saved['metadata']['task']['output_files']),set(result['output_files']))
