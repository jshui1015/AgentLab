import json
import tempfile
import unittest
from pathlib import Path

from src.orchestration.artifacts import collect_inputs, validate_contracts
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
