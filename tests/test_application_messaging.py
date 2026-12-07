"""Real checkpoint/Router tests, without models or external services."""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.application import runs, messaging
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import AgentProfile, Conversation, Message, SubTask
from src.orchestration.negotiation import Negotiator
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.llm.scripted import ScriptedClient


class ApplicationMessagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_id = "a" * 32
        patcher = patch.object(runs, "PROJECT_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.workspace = self.root / "runs" / self.run_id
        self.store = CheckpointStore(self.workspace / "checkpoint.sqlite")
        self.registry = AgentRegistry()
        self.registry.register_human()
        self.agents = ("supervisor", "researcher", "coder", "verifier")
        for role in self.agents:
            self.registry.register(AgentProfile(role, role))
        self.router = MessageRouter(self.registry)
        self.group = self.router.create_conversation("supervisor", Conversation(("human:user", *self.agents)))
        self.direct = {role: self.router.create_conversation("human:user", Conversation(("human:user", role), kind="direct"))
                       for role in self.agents}
        self.foreign = self.router.create_conversation("coder", Conversation(("coder", "verifier"), kind="direct"))
        self.saved = {"task_id": self.run_id, "phase": "safe", "nodes": [], "revisions": 0,
                      "results": {"completed": {"success": True}}, "continuations": {"paused": {"keep": "unchanged"}},
                      "metadata": {"keep": "metadata"},
                      "negotiation": {"conversation_id": self.group.id, "sessions": {}, "events": [],
                                      "router": self.router.snapshot()}}
        self.store.save(self.saved)

    def send(self, text="message", conversation=None, recipients=("coder",)):
        return messaging.send_message(self.run_id, "human:user", conversation or self.direct["coder"].id, recipients, text)

    def disk_state(self):
        return {str(p.relative_to(self.workspace)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.workspace.rglob("*")}

    def test_course_markdown_creates_group_and_infers_scenario(self):
        import contextlib
        import io
        from src.cli.app import main

        path = self.root / "01_role_initialization.md"
        actors = {"lead": "Technical Lead", "dev": "Developer", "qa": "Tester", "release": "Release"}
        rows = ["| Agent ID | Role |", "| --- | --- |"]
        rows.extend(f"| `{actor}` | {title} |" for actor, title in actors.items())
        for actor, title in actors.items():
            rows.extend(["", f"## {title} ({actor})", "", "```text", f"Prompt for {actor}.", "```"])
        path.write_bytes(("\r\n".join(rows) + "\r\n").encode("utf-8-sig"))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["create-scenario", "--roles-file", str(path)]), 0)
        run_id = output.getvalue().splitlines()[0].split()[-1]
        metadata = runs.read_run_checkpoint(run_id)["metadata"]
        self.assertEqual(metadata["scenario"], "software")
        self.assertEqual(metadata["scenario_roles"]["qa"], {
            "role": "verifier", "title": "Tester", "prompt": "Prompt for qa.",
        })

    def test_custom_scenario_config_creates_roster_and_checks_permissions(self):
        import contextlib
        import io
        import json
        from src.application.scenarios import load_config
        from src.cli.app import main

        config = self.root / "team.json"
        team = {"name": "Custom team", "agents": [
            {"id": "planner", "role": "supervisor", "title": "Planner", "prompt": "Coordinate."},
            {"id": "writer", "role": "coder", "title": "Writer", "prompt": "Write reports.",
             "tools": ["write_file", "read_file", "web_search"]},
            {"id": "reviewer", "role": "verifier", "title": "Reviewer", "prompt": "Verify sources."},
        ]}
        config.write_text(json.dumps(team), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["create-scenario", "--config", str(config)]), 0)
        run_id = output.getvalue().splitlines()[0].split()[-1]
        saved = runs.read_run_checkpoint(run_id)
        self.assertEqual(saved["metadata"]["scenario_roles"]["writer"]["tools"],
                         ["write_file", "read_file", "web_search"])
        group = next(row for row in messaging.list_conversations(run_id) if row["kind"] == "group")
        self.assertEqual(group["member_ids"], ["human:user", "planner", "writer", "reviewer"])

        team["agents"][-1]["tools"] = ["git_push"]
        config.write_text(json.dumps(team), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid tools for verifier"):
            load_config(config)

    def test_group_clarifications_keep_original_claim_and_prior_answers(self):
        from src.application import group_tasks

        claim = 'Fact-check “AI-writing detectors can reliably identify AI-written assignments.”'
        first, second, third = ("1" * 32, "2" * 32, "3" * 32)
        fixture = self.root / "fact-check.json"
        replies = [claim, "Focus on independent accuracy evidence.", "Use Markdown."]
        with patch.object(group_tasks, "_task_for_goal", side_effect=[
            (None, "Which evidence should the article emphasize?"),
            (None, "Which format should the article use?"),
            (fixture, None),
        ]) as plan, patch.object(group_tasks, "_answers_pending_question", return_value=True), patch.object(
            runs, "start_run", return_value={"status": "SUCCEEDED"}
        ) as start:
            for text, identity in zip(replies, (first, second, third), strict=True):
                group_tasks.launch_auto(self.run_id, "human:user", self.group.id, text, identity)
        resolved = plan.call_args.args[0]
        for text in replies:
            self.assertIn(text, resolved)
        start.assert_called_once()
        entries = runs.read_run_checkpoint(self.run_id)["metadata"]["group_launches"]
        self.assertEqual(entries[first]["answered_by"], second)
        self.assertEqual(entries[second]["answered_by"], third)

    def test_group_task_replans_an_unsupported_web_stack_after_clarification(self):
        import json
        from src.application import group_tasks
        from src.orchestration.tasks import load_task_definition

        goal = "Build a room booking system and ask me about deployment first."
        answer = "Use a shared server and a SQLite or Postgres database."
        clarification = "Should it run on a shared server or use a shared file?"

        def intent(outputs):
            return json.dumps({"kind": "task", "task": {
                "name": "booking", "goal": "Build the shared booking system.",
                "inputs": {}, "outputs": outputs, "validator": "agent",
            }})

        client = Mock()
        client.complete_json.side_effect = [
            json.dumps({"kind": "clarify", "content": clarification}),
            '{"route":"answer"}',
            intent(["app.js", "README.md"]),
            intent(["app.py", "README.md"]) + "}",
            intent(["app.py", "README.md"]),
        ]
        with patch.object(group_tasks.chat, "_client", return_value=client), patch.object(
            runs, "start_run", return_value={"status": "SUCCEEDED"}
        ) as start:
            group_tasks.launch_auto(self.run_id, "human:user", self.group.id, goal, "1" * 32)
            result = group_tasks.launch_auto(self.run_id, "human:user", self.group.id, answer, "2" * 32)
        self.assertEqual(result["status"], "SUCCEEDED")
        definition = load_task_definition(start.call_args.args[0], self.root)
        self.assertEqual(definition.outputs, ("app.py", "README.md"))
        self.assertEqual(definition.original_user_request, goal)
        self.assertEqual(definition.clarifications[0]["answer"], answer)
        self.assertIn("app.js", client.complete_json.call_args_list[3].args[0][-1]["content"])
        self.assertTrue(all(msg["role"] != "assistant" for msg in client.complete_json.call_args.args[0]))

    def test_resending_a_failed_clarification_retries_in_place(self):
        from src.application import group_tasks

        goal = "Build an application."
        answer = "Use a shared server."
        planned = self.root / "task.json"
        with patch.object(group_tasks, "_task_for_goal", side_effect=[
            (None, "Which deployment?"), ValueError("unsupported output"), (planned, None),
        ]) as plan, patch.object(group_tasks, "_answers_pending_question", return_value=True), patch.object(
            runs, "start_run", return_value={"status": "SUCCEEDED"}
        ) as start:
            group_tasks.launch_auto(self.run_id, "human:user", self.group.id, goal, "1" * 32)
            with self.assertRaisesRegex(ValueError, "unsupported output"):
                group_tasks.launch_auto(self.run_id, "human:user", self.group.id, answer, "2" * 32)
            result = group_tasks.launch_auto(self.run_id, "human:user", self.group.id, answer, "3" * 32)
        self.assertEqual(result["status"], "SUCCEEDED")
        start.assert_called_once()
        self.assertEqual(start.call_args.kwargs["group_origin"]["message_id"], "2" * 32)
        self.assertEqual(plan.call_args.kwargs["original_user_request"], goal)
        self.assertEqual(plan.call_args.kwargs["clarifications"][-1]["answer"], answer)

    def test_saved_roles_start_an_independent_conversation(self):
        import json

        from src.application import scenarios

        config = self.root / "team.json"
        config.write_text(json.dumps({"name": "Reusable team", "agents": [
            {"id": "lead", "role": "supervisor", "title": "Lead", "prompt": "Coordinate."},
            {"id": "dev", "role": "coder", "title": "Developer", "prompt": "Build.",
             "tools": ["read_file", "write_file"]},
            {"id": "qa", "role": "verifier", "title": "QA", "prompt": "Review."},
        ]}), encoding="utf8")
        prior, conversation = scenarios.create_group(config=config)
        messaging.send_message(prior, "human:user", conversation, ("dev",), "Original message")
        fresh, new_conversation = scenarios.start_from_settings(prior)

        self.assertNotEqual(prior, fresh)
        self.assertNotEqual(conversation, new_conversation)
        self.assertEqual(runs.read_run_checkpoint(prior)["metadata"], runs.read_run_checkpoint(fresh)["metadata"])
        self.assertEqual(messaging.list_visible_messages(fresh, "human:user", new_conversation), [])
        self.assertEqual(len(messaging.list_visible_messages(prior, "human:user", conversation)), 1)
        self.assertEqual(len({row["settings_key"] for row in scenarios.list_groups()}), 1)

    def test_newsroom_publication_contract_survives_evidence_only_model_plan(self):
        import json
        from src.application import group_tasks
        from src.application.scenarios import PROFILES
        from src.orchestration.tasks import load_task_definition

        roles = PROFILES["newsroom"]
        goal = ("We want to produce a news report on AI on HKUST University Campuses for students and faculty. "
                "Please choose a specific recent event worth reporting, investigate it, and prepare the report "
                "for publication across different channels.")
        response = {"kind": "task", "task": {"name": "coverage", "goal": "Gather evidence",
                    "inputs": {}, "outputs": ["sources.md"], "validator": "agent"}}
        client = Mock()
        client.complete_json.return_value = json.dumps(response)
        with patch.object(group_tasks.chat, "_client", return_value=client):
            path, clarification = group_tasks._task_for_goal(goal, roles)
        self.assertIsNone(clarification)
        definition = load_task_definition(path, self.root)
        self.assertEqual(definition.outputs, ("news_report.md", "channel_pack.txt", "sources.md"))
        self.assertEqual(definition.memory_mode, "on")
        self.assertIn("at least two distinct", definition.goal)
        self.assertTrue(definition.planning["needs_research"])
        self.assertEqual(group_tasks._publication_outputs(
            "Write a fact-check article for students and faculty", roles), ())

    def test_newsroom_proposal_choice_overrides_full_publication_outputs(self):
        import json
        from src.application import group_tasks
        from src.application.scenarios import PROFILES
        from src.orchestration.tasks import load_task_definition

        roles = PROFILES["newsroom"]
        original = ("We want to produce a news report on AI on HKUST University Campuses for students and faculty. "
                    "Please choose a recent event, investigate it, and prepare the report across different channels.")
        question = ("Should I (a) research and deliver only an evidence-backed story proposal for your approval "
                    "before any drafting, or (b) produce the full publication package?")
        self.assertTrue(group_tasks._clarification_selects_proposal_only([
            {"question": question, "answer": "a"},
        ]))
        self.assertFalse(group_tasks._clarification_selects_proposal_only([
            {"question": question, "answer": "b"},
        ]))
        goal = (original + "\n\nUser clarification replies (latest takes precedence):\n"
                + f"Question: {question}\nUser reply: a")
        response = {"kind": "task", "needs_research": True, "task": {"name": "proposal",
                    "goal": "Research a candidate and write an approval-only story proposal",
                    "inputs": {}, "outputs": ["story_proposal.md"], "validator": "agent"}}
        client = Mock()
        client.complete_json.return_value = json.dumps(response)

        with patch.object(group_tasks.chat, "_client", return_value=client):
            path, clarification = group_tasks._task_for_goal(
                goal,
                roles,
                original_user_request=original,
                clarifications=[{"question": question, "answer": "a"}],
            )

        self.assertIsNone(clarification)
        definition = load_task_definition(path, self.root)
        self.assertEqual(definition.outputs, ("story_proposal.md", "sources.md"))
        self.assertNotIn("Mandatory publication acceptance", definition.goal)

    def test_delegated_newsroom_research_starts_despite_planner_clarification(self):
        from src.application import group_tasks
        from src.application.scenarios import PROFILES
        from src.orchestration.tasks import load_task_definition

        goal = "Choose a recent event, investigate it, and write a news report across different channels."
        replies = [
            {"question": "Should I pick the event?", "answer": "Propose a candidate for approval before drafting."},
            {"question": "Which campuses?", "answer": "Include Guangzhou."},
            {"question": "Can you provide a link?", "answer": "Try to find candidates again."},
        ]
        client = Mock()
        client.complete_json.return_value = '{"kind":"clarify","content":"Please send an announcement URL."}'
        with patch.object(group_tasks.chat, "_client", return_value=client):
            for clarifications, outputs in (
                ([], ("news_report.md", "channel_pack.txt", "sources.md")),
                (replies, ("story_proposal.md", "sources.md")),
            ):
                with self.subTest(clarifications=bool(clarifications)):
                    path, question = group_tasks._task_for_goal(
                        goal, PROFILES["newsroom"], clarifications=clarifications)
                    self.assertIsNone(question)
                    task = load_task_definition(path, self.root)
                    self.assertEqual(task.outputs, outputs)
                    self.assertTrue(task.planning["needs_research"])
                    self.assertEqual(list(task.clarifications), clarifications)

    def test_investment_proposal_prompt_scopes_research_to_selected_securities(self):
        import json
        from src.application import group_tasks
        from src.application.scenarios import PROFILES

        goal = ("I have HKD 1,000,000 and want a simulated investment proposal for US stocks, "
                "with research, allocation rationale, and risks.")
        response = {"kind": "task", "needs_research": True, "task": {
            "name": "proposal", "goal": "Prepare an illustrative portfolio proposal",
            "inputs": {}, "outputs": ["proposal.md"], "validator": "agent",
        }}
        client = Mock()
        client.complete_json.return_value = json.dumps(response)

        with patch.object(group_tasks.chat, "_client", return_value=client):
            path, clarification = group_tasks._task_for_goal(goal, PROFILES["newsroom"])

        self.assertIsNone(clarification)
        planner_system = client.complete_json.call_args.args[0][0]["content"]
        self.assertIn("research only securities selected for that allocation", planner_system)
        self.assertIn(
            "Do not allocate any amount to a security unless supporting evidence was actually fetched",
            planner_system,
        )
        self.assertIn(
            "Every selected ETF must have fetched official issuer evidence for both its expense ratio and",
            planner_system,
        )
        self.assertIn("fewer holdings—even a single fully evidenced fund", planner_system)
        self.assertIn("current FX rate is retrieved from an official source", planner_system)
        self.assertIn("Do not make historical valuation, return, or drawdown-likelihood claims", planner_system)
        self.assertIn("checks actually run or reviews recorded in the task results", planner_system)
        self.assertIn("Do not include tax, estate, or regulatory-rate claims", planner_system)

    def test_group_launch_and_retry_route_one_request_and_receipt(self):
        from src.application import group_tasks

        message_id = "b" * 32
        goal = "Analyze and implement a sorting module."
        self.send("Earlier group message", self.group.id)

        def start(path, *, group_origin):
            child = group_origin["child_run_id"]
            store = CheckpointStore(self.root / "runs" / child / "checkpoint.sqlite")
            store.save({"phase": "safe", "task_id": child, "nodes": [], "revisions": 0,
                        "metadata": {"group_origin": group_origin, "task": {"output_files": ["sort.py"]}},
                        "timing": {"status": "WAITING_APPROVAL"}})
            return group_tasks.sync_receipt(group_origin)

        with patch.object(group_tasks, "_task_for_goal", return_value=("task.json", None)) as plan, \
             patch.object(runs, "start_run", side_effect=start) as create, \
             patch.object(runs, "get_run_status", return_value={"status": "WAITING_APPROVAL"}):
            arguments = (self.run_id, "human:user", self.group.id, goal, message_id)
            group_tasks.launch(*arguments)
            group_tasks.launch(*arguments)
            with self.assertRaisesRegex(ValueError, "different request"):
                group_tasks.launch(*arguments[:3], "Different goal", message_id)
            plan.assert_called_once_with(goal, original_user_request=goal, clarifications=())
            create.assert_called_once()
            origin = create.call_args.kwargs["group_origin"]

        with patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
            group_tasks.sync_receipt(origin)
            group_tasks.sync_receipt(origin)
        history = messaging.list_visible_messages(self.run_id, "human:user", self.group.id)
        self.assertEqual([item["kind"] for item in history],
                         ["text", "task_request", "task_receipt", "task_receipt", "task_receipt"])
        self.assertEqual(history[1]["id"], message_id)
        self.assertEqual(history[-1]["task_id"], origin["child_run_id"])
        self.assertIn("sort.py", history[-1]["content"])
        self.assertEqual(messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id), [])

    def test_continue_latest_freezes_same_group_verified_outputs_and_excludes_private_messages(self):
        import json
        from src.application import group_tasks
        from src.orchestration.tasks import load_task_definition

        def start(path, *, group_origin):
            child = group_origin["child_run_id"]
            workspace = self.root / "runs" / child
            store = CheckpointStore(workspace / "checkpoint.sqlite")
            (workspace / "sort.py").write_bytes(b"pass\n")
            store.save({"phase": "safe", "task_id": child, "nodes": [], "revisions": 0,
                        "metadata": {"group_origin": group_origin, "task": {"output_files": ["sort.py"]}},
                        "results": {"review": {"success": True, "verified_artifacts": {"sort.py": "pass\n"}}}})
            return group_tasks.sync_receipt(group_origin)

        with patch.object(group_tasks, "_task_for_goal", return_value=("task.json", None)), \
             patch.object(runs, "start_run", side_effect=start), \
             patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
            group_tasks.launch(self.run_id, "human:user", self.group.id, "Build sorter", "b" * 32)
            previous_id = next(iter(self.store.load()["metadata"]["group_launches"].values()))["origin"]["child_run_id"]
            group_tasks.launch(self.run_id, "human:user", self.group.id, "Build a newer sorter", "d" * 32)
        self.send("private secret")
        response = {"kind": "task", "task": {"name": "followup", "goal": "Explain sorter",
                    "inputs": {}, "outputs": ["guide.md"], "validator": "agent"}}
        client = Mock()
        client.complete_json.return_value = json.dumps(response)
        with patch.object(group_tasks.chat, "_client", return_value=client), \
             patch.object(runs, "start_run", return_value={"status": "SUCCEEDED"}) as create, \
             patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
            group_tasks.launch(self.run_id, "human:user", self.group.id, "Build a guide", "c" * 32,
                               continue_from=previous_id)
        task_path = create.call_args.args[0]
        origin = create.call_args.kwargs["group_origin"]
        definition = load_task_definition(task_path, self.root)
        self.assertEqual(origin["previous_run_id"], previous_id)
        self.assertIn("Build sorter", definition.goal)
        self.assertNotIn("private secret", definition.goal)
        previous = self.root / "runs" / origin["previous_run_id"] / "sort.py"
        previous.write_text("changed", encoding="utf-8")
        self.assertEqual(definition.inputs["previous/sort.py"].read_bytes(), b"pass\n")
        with patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
            with self.assertRaisesRegex(ValueError, "changed since verification"):
                grants, _ = group_tasks._previous_delivery(origin)
                grants[0].read_snapshot()

    @unittest.skipUnless(os.name == "posix", "requires directory symlinks")
    def test_previous_delivery_accepts_symlinked_project_root(self):
        from src.application import group_tasks

        actual = self.root / "actual-project"
        actual.mkdir()
        alias = self.root / "project-alias"
        alias.symlink_to(actual.resolve(), target_is_directory=True)
        previous_id = "b" * 32
        origin = {"source_run_id": self.run_id, "conversation_id": self.group.id,
                  "previous_run_id": previous_id}
        workspace = actual / "runs" / previous_id
        store = CheckpointStore(workspace / "checkpoint.sqlite")
        (workspace / "sort.py").write_text("pass\n", encoding="utf-8")
        store.save({"phase": "safe", "task_id": previous_id, "nodes": [], "revisions": 0,
                    "metadata": {"group_origin": origin, "task": {"output_files": ["sort.py"]}},
                    "results": {"qa": {"success": True, "verified_artifacts": {"sort.py": "pass\n"}}}})
        with patch.object(runs, "PROJECT_ROOT", alias), patch.object(
                runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
            grants, _ = group_tasks._previous_delivery(origin)
        self.assertEqual(grants[0].destination, "previous/sort.py")
        self.assertEqual(grants[0].read_snapshot(), b"pass\n")

    def test_continuation_preserves_verified_templates_and_runtime_dependencies(self):
        from types import SimpleNamespace
        from src.application import group_tasks

        previous = tuple(SimpleNamespace(destination="previous/" + name) for name in (
            "app.py", "templates/book.html", "templates/nested/base.html", "templates/index.html",
            "static/style.css", "static/app.js", "other/templates/unrelated.html",
        ))
        prior = {"runtime": ["flask", "sqlalchemy"], "test": ["pytest"]}
        task = {"goal": "Add a dashboard", "outputs": ["app.py", "templates/dashboard.html", "templates/index.html"],
                "python_dependencies": {"runtime": ["flask==3.1.0"], "test": []}}
        group_tasks._preserve_previous_runtime(task, previous, prior)
        self.assertEqual(task["outputs"], [
            "app.py", "templates/dashboard.html", "templates/index.html",
            "static/app.js", "static/style.css", "templates/book.html", "templates/nested/base.html",
        ])
        self.assertEqual(task["python_dependencies"], {"runtime": ["flask==3.1.0", "sqlalchemy"], "test": []})
        docs = {"goal": "Write a guide", "outputs": ["guide.md"]}
        group_tasks._preserve_previous_runtime(docs, previous, prior)
        self.assertEqual(docs, {"goal": "Write a guide", "outputs": ["guide.md"]})

    def test_continuation_accepts_more_than_eight_verified_files_and_outputs(self):
        import json
        from src.application import group_tasks
        from src.orchestration.artifacts import write_text
        from src.orchestration.tasks import load_task_definition

        prior_id = "b" * 32
        origin = {"source_run_id": self.run_id, "conversation_id": self.group.id,
                  "previous_run_id": prior_id}
        previous = {f"templates/page_{i}.html": f"<p>{i}</p>" for i in range(9)}
        previous["app.py"] = "pass\n"
        root = self.root / "runs" / prior_id
        write_text(root, previous)
        CheckpointStore(root / "checkpoint.sqlite").save({
            "task_id": prior_id, "phase": "safe", "nodes": [], "revisions": 0,
            "metadata": {"group_origin": origin, "task": {"output_files": list(previous)}},
            "results": {"qa": {"success": True, "verified_artifacts": previous}},
        })
        client = Mock()
        client.complete_json.return_value = json.dumps({"kind": "task", "task": {
            "name": "extend_web", "goal": "Extend the existing application.", "inputs": {},
            "outputs": ["app.py", "templates/dashboard.html", "static/dashboard.css"],
            "validator": "agent", "feature_entries": [{
                "name": "Analytics", "path": "analytics", "purpose": "Explore application metrics",
                "implementation_files": ["app.py", "templates/dashboard.html"],
            }],
        }})
        with patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}), patch.object(
                group_tasks.chat, "_client", return_value=client):
            grants, dependencies = group_tasks._previous_delivery(origin)
            path, question = group_tasks._task_for_goal(
                "Extend the application.", previous=grants, previous_dependencies=dependencies)
        self.assertIsNone(question)
        definition = load_task_definition(path, self.root)
        self.assertEqual(len(definition.outputs), 12)
        self.assertEqual(len(definition.inputs), 10)
        self.assertIn("templates/page_8.html", definition.outputs)
        self.assertEqual(definition.inputs["previous/app.py"].read_text(encoding="utf-8"), "pass\n")
        self.assertEqual(definition.feature_entries[0]["path"], "/analytics")

    def test_followup_uses_current_message_and_can_select_an_older_delivery(self):
        from src.application import group_tasks

        client = Mock()
        client.complete_json.return_value = '{"mode":"continue","reference":"booking","latest":false}'
        goal = "Add a dashboard to the booking system"
        with patch.object(group_tasks.chat, "_client", return_value=client):
            choice = group_tasks._followup_intent(goal)
        prompts, = client.complete_json.call_args.args
        self.assertEqual(prompts[-1], {"role": "user", "content": goal})
        candidates = [("newer", "Write a press release, press.md"),
                      ("older", "Implement meeting room booking, booking.py")]
        self.assertEqual(group_tasks._match_delivery(choice, candidates), "older")
        self.assertIsNone(group_tasks._match_delivery(
            {"reference": "", "latest": False}, candidates))
        self.assertIsNone(group_tasks._match_delivery(choice, candidates + [("third", "booking notes")]))

    def test_followup_matches_original_goal_after_clarification(self):
        from src.application import group_tasks

        actor = "human:user"
        goal = "Build a meeting room booking system."
        answer = "Use a shared JSON file."
        followup = "Extend the meeting room booking system with a dashboard."
        question = "Which storage format should it use?"
        expected_snapshot = ()

        def start(path, *, group_origin):
            if "previous_run_id" in group_origin:
                return {"status": "SUCCEEDED"}
            child = group_origin["child_run_id"]
            CheckpointStore(self.root / "runs" / child / "checkpoint.sqlite").save({
                "task_id": child, "phase": "safe", "nodes": [], "revisions": 0,
                "metadata": {"group_origin": group_origin, "task": {"output_files": ["app.py"]}},
            })
            return group_tasks.sync_receipt(group_origin)

        choice = {"mode": "continue", "reference": "meeting room booking system", "latest": False}
        with patch.object(group_tasks, "_task_for_goal", side_effect=[
            (None, question), ("task.json", None), ("followup.json", None), ("followup.json", None),
        ]) as plan, patch.object(group_tasks, "_answers_pending_question", return_value=True), patch.object(
            group_tasks, "_followup_intent", return_value=choice,
        ), patch.object(group_tasks, "_previous_delivery", return_value=(expected_snapshot, None)), patch.object(
            runs, "start_run", side_effect=start,
        ), patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
            group_tasks.launch_auto(self.run_id, actor, self.group.id, goal, "1" * 32)
            group_tasks.launch_auto(self.run_id, actor, self.group.id, answer, "2" * 32)
            result = group_tasks.launch_auto(self.run_id, actor, self.group.id, followup, "3" * 32)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertIs(plan.call_args.kwargs["previous"], expected_snapshot)
            stored = self.store.load()["metadata"]["group_launches"]["3" * 32]["request_context"]
            self.assertEqual(stored["request_id"], "3" * 32)
            self.assertEqual(stored["original_goal"], followup)
            self.assertEqual(stored["intent"], "continuation")
            self.assertTrue(stored["parent_run_id"])
            self.assertEqual(stored["inherited_artifact_snapshot"], {})

            group_tasks.launch(self.run_id, actor, self.group.id, followup, "4" * 32,
                               routing_question=group_tasks._DELIVERY_QUESTION)
            result = group_tasks.launch_auto(self.run_id, actor, self.group.id, "Use app.py.", "5" * 32)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertIs(plan.call_args.kwargs["previous"], expected_snapshot)
            self.assertEqual(plan.call_args.kwargs["original_user_request"], followup)

        entries = self.store.load()["metadata"]["group_launches"]
        prior = entries["2" * 32]["origin"]["child_run_id"]
        self.assertEqual(entries["3" * 32]["origin"]["previous_run_id"], prior)
        self.assertEqual(entries["5" * 32]["origin"]["previous_run_id"], prior)

    def test_group_launch_rejects_private_and_inaccessible_conversations(self):
        from src.application import group_tasks

        with patch.object(group_tasks, "_task_for_goal") as plan:
            for conversation in (self.direct["coder"], self.foreign):
                with self.assertRaisesRegex(ValueError, "group conversation"):
                    group_tasks.launch(self.run_id, "human:user", conversation.id, "Build a module", "b" * 32)
            plan.assert_not_called()

    def test_human_can_list_group_and_own_private_conversations_only(self):
        conversations = messaging.list_conversations(self.run_id)
        self.assertEqual(len(conversations), 5)
        self.assertEqual({c["id"] for c in conversations}, {self.group.id, *(c.id for c in self.direct.values())})
        self.assertNotIn(self.foreign.id, [c["id"] for c in conversations])
        with self.assertRaisesRegex(ValueError, "无权访问"):
            messaging.list_visible_messages(self.run_id, "human:user", self.foreign.id)

    def test_coder_private_and_targeted_group_messages_are_isolated(self):
        private = self.send("private-coder")
        group = self.send("targeted-coder", self.group.id)
        self.send("private-verifier", self.direct["verifier"].id, ("verifier",))
        router = messaging._restore_router(runs.read_run_checkpoint(self.run_id))
        negotiate = Negotiator(router, self.group.id, {})
        coder = negotiate.visible_messages("coder", self.run_id)
        verifier = negotiate.visible_messages("verifier", self.run_id)
        self.assertEqual({m["id"] for m in coder}, {private["id"], group["id"]})
        self.assertEqual([m["content"] for m in verifier], ["private-verifier"])
        self.assertNotIn("private-coder", [m.content for m in router.history("coder", self.group.id)])
        self.assertEqual(messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id)[0]["content"], "private-coder")

    def test_receivers_identity_and_content_are_validated_without_checkpoint_changes(self):
        before = self.store.path.read_bytes()
        for actor in ("coder", "human:other", None):
            for operation in (lambda: messaging.list_conversations(self.run_id, actor),
                              lambda: messaging.list_visible_messages(self.run_id, actor, self.group.id),
                              lambda: messaging.send_message(self.run_id, actor, self.group.id, ("coder",), "message")):
                with self.assertRaises(ValueError):
                    operation()
        for recipients in ((), ("coder", "coder"), ("verifier",), ("unknown",), "coder", (None,)):
            with self.assertRaises(ValueError):
                self.send(recipients=recipients)
        for text in ("", " ", None):
            with self.assertRaises(ValueError):
                self.send(text=text)
        self.assertEqual(before, self.store.path.read_bytes())

    def test_sends_survive_reload_keep_old_messages_and_preserve_all_other_state(self):
        first, second = self.send("first"), self.send("second")
        self.assertNotEqual(first["id"], second["id"])
        saved = runs.read_run_checkpoint(self.run_id)
        records = messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id)
        self.assertEqual([r["content"] for r in records], ["first", "second"])
        self.assertEqual(saved["results"], self.saved["results"])
        self.assertEqual(saved["continuations"], self.saved["continuations"])
        self.assertEqual(saved["metadata"], self.saved["metadata"])
        self.assertEqual(saved["negotiation"]["sessions"], {})
        self.assertEqual(saved["version"], 1)

    def test_safe_phase_and_shared_graph_lock_are_required(self):
        for phase in ("handler:code", "unknown:code", "delegation"):
            self.store.save({**self.saved, "phase": phase})
            before = self.disk_state()
            with self.assertRaisesRegex(ValueError, "不安全"):
                self.send()
            self.assertEqual(before, self.disk_state())
        self.store.save(self.saved)
        with self.store.lease():
            before = self.store.path.read_bytes()
            with self.assertRaisesRegex(ValueError, "另一个进程"):
                self.send()
            self.assertEqual(before, self.store.path.read_bytes())

    def test_writer_reloads_snapshot_after_lock_instead_of_losing_intervening_changes(self):
        original_lease = CheckpointStore.lease
        from contextlib import contextmanager
        @contextmanager
        def lease(store):
            saved = store.load()
            saved["metadata"]["arrived_after_preflight"] = True
            store.save(saved)
            with original_lease(store):
                yield
        with patch.object(CheckpointStore, "lease", lease):
            self.send()
        self.assertTrue(self.store.load()["metadata"]["arrived_after_preflight"])

    def test_queries_are_read_only_and_never_load_models(self):
        self.send()
        before = self.disk_state()
        with patch.object(CheckpointStore, "__init__", side_effect=AssertionError("store initialized")), \
             patch.object(runs, "create_agent", side_effect=AssertionError("model initialized")):
            messaging.list_conversations(self.run_id)
            messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id)
        self.assertEqual(before, self.disk_state())

    def test_old_run_has_clear_error_without_migration(self):
        old = copy.deepcopy(self.saved)
        old["negotiation"]["router"] = {"conversations": [{"id": "legacy", "kind": "group", "member_ids": list(self.agents)}], "messages": []}
        self.store.save(old)
        before = self.store.path.read_bytes()
        for operation in (lambda: messaging.list_conversations(self.run_id), lambda: self.send()):
            with self.assertRaisesRegex(ValueError, "旧运行不会自动迁移"):
                operation()
        self.assertEqual(before, self.store.path.read_bytes())

    def test_missing_corrupt_and_malformed_checkpoints_fail_without_creation(self):
        for run_id in ("../outside", "b" * 32):
            with self.assertRaises((ValueError, FileNotFoundError)):
                messaging.list_conversations(run_id)
        self.store.path.unlink()
        before = self.disk_state()
        with self.assertRaisesRegex(ValueError, "没有可用检查点"):
            self.send()
        self.assertEqual(before, self.disk_state())
        self.store.path.write_bytes(b"not a database")
        with self.assertRaisesRegex(ValueError, "无法读取检查点"):
            messaging.list_conversations(self.run_id)
        self.store.path.unlink()
        for negotiation in (None, {"router": {}}, {"router": {"conversations": [None], "messages": []}}):
            self.store = CheckpointStore(self.store.path)
            self.store.save({**self.saved, "negotiation": negotiation})
            with self.assertRaises(ValueError):
                messaging.list_conversations(self.run_id)

    def test_negotiation_after_restore_receives_human_private_message_without_other_private_data(self):
        self.send("human-to-coder")
        self.send("human-to-verifier", self.direct["verifier"].id, ("verifier",))
        saved = runs.read_run_checkpoint(self.run_id)
        router = MessageRouter(self.registry)
        client = ScriptedClient(['{"name":"accept_task","arguments":{}}'])
        captured = []
        original_complete = client.complete
        def complete(messages):
            captured.append(str(messages))
            return original_complete(messages)
        client.complete = complete
        negotiator = Negotiator(router, "restored-by-checkpoint", {"coder": client})
        negotiator.restore(saved["negotiation"])
        node = SubTask(self.run_id, "work", ("done",), assigned_agent_id="coder")
        self.assertTrue(negotiator(node, {})["accepted"])
        self.assertIn("human-to-coder", captured[0])
        self.assertNotIn("human-to-verifier", captured[0])
