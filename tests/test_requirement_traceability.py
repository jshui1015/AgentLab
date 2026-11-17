import unittest
import json
from types import SimpleNamespace
from pathlib import Path

from src.orchestration.models import Task
from src.orchestration.planning import short_plan
from src.orchestration.requirements import append_inferred_requirement, validate_requirement_ledger
from src.orchestration.source_policy import drop_implicit_source_counts


class RequirementLedgerTests(unittest.TestCase):
    def setUp(self):
        self.criteria = ["Shared bookings cannot overlap across users."]
        self.nodes = [SimpleNamespace(acceptance_criteria=self.criteria)]
        self.user_request = "Build a team booking system that prevents overlapping bookings."
        self.ledger = [{
            "id": "R1",
            "requirement": "Prevent overlapping team bookings.",
            "origin": "user_request",
            "source_quote": "prevents overlapping bookings",
            "critical": True,
            "acceptance_criteria": self.criteria,
            "material_assumption": False,
        }]

    def test_accepts_requirement_mapped_to_exact_source_and_criterion(self):
        result = validate_requirement_ledger(
            {"requirement_ledger": self.ledger},
            self.nodes,
            self.user_request,
        )
        self.assertEqual(result, tuple(self.ledger))

    def test_normalizes_source_count_before_matching_ledger_criteria(self):
        request = "Choose a recent event for our campus."
        original = "The proposal lists at least one credible supporting source link."
        normalized = drop_implicit_source_counts(original, request)
        ledger = [dict(
            self.ledger[0],
            requirement="The proposal cites supporting evidence.",
            source_quote="recent event",
            acceptance_criteria=[original],
        )]
        nodes = [SimpleNamespace(acceptance_criteria=[normalized])]

        result = validate_requirement_ledger(
            {"requirement_ledger": ledger}, nodes, request
        )

        self.assertEqual(result[0]["acceptance_criteria"], [normalized])

    def test_auto_added_document_check_is_traced_as_an_inference(self):
        criterion = "Check user documentation against the verified delivery."
        ledger = list(self.ledger)
        append_inferred_requirement(ledger, criterion, criterion)
        nodes = [SimpleNamespace(acceptance_criteria=[*self.criteria, criterion])]

        result = validate_requirement_ledger(
            {"requirement_ledger": ledger}, nodes, self.user_request
        )

        self.assertEqual(result[-1]["origin"], "inference")
        self.assertFalse(result[-1]["critical"])

    def test_short_plan_emits_a_valid_traceability_ledger(self):
        request = "Implement a Fibonacci function."
        task = Task(
            request,
            Path("."),
            output_files=("fibonacci.py",),
            planning={"scope": "single_coder"},
            original_user_request=request,
            requirement_tracking=True,
        )
        plan = json.loads(short_plan(task))
        nodes = [
            SimpleNamespace(acceptance_criteria=row["acceptance_criteria"])
            for row in plan["subtasks"]
        ]
        ledger = validate_requirement_ledger(plan, nodes, request)
        self.assertEqual(len(ledger), 1)
        self.assertFalse(ledger[0]["material_assumption"])

    def test_rejects_source_quote_not_in_original_request(self):
        ledger = [dict(self.ledger[0], source_quote="offline single-browser application")]
        with self.assertRaisesRegex(ValueError, "精确子串"):
            validate_requirement_ledger({"requirement_ledger": ledger}, self.nodes, self.user_request)

    def test_incomplete_ledger_error_also_explains_source_quote_rules(self):
        incomplete = dict(self.ledger[0])
        incomplete.pop("material_assumption")
        with self.assertRaisesRegex(ValueError, "不能引用生成的goal或验收条件"):
            validate_requirement_ledger(
                {"requirement_ledger": [incomplete]}, self.nodes, self.user_request
            )

    def test_untracked_plan_criterion_is_added_as_inference(self):
        criterion = "The application is available to every team member."
        nodes = [SimpleNamespace(acceptance_criteria=[*self.criteria, criterion])]

        result = validate_requirement_ledger(
            {"requirement_ledger": list(self.ledger)}, nodes, self.user_request
        )

        self.assertEqual(result[-1]["origin"], "inference")
        self.assertEqual(result[-1]["source_quote"], "")
        self.assertEqual(result[-1]["acceptance_criteria"], [criterion])
        self.assertFalse(result[-1]["critical"])

    def test_inferred_untracked_criteria_respect_ledger_limit(self):
        ledger = [dict(self.ledger[0], id=f"R{index}") for index in range(1, 65)]
        criterion = "The application is available to every team member."
        nodes = [SimpleNamespace(acceptance_criteria=[*self.criteria, criterion])]

        with self.assertRaisesRegex(ValueError, "不能超过 64 项"):
            validate_requirement_ledger(
                {"requirement_ledger": ledger}, nodes, self.user_request
            )

    def test_rejects_unconfirmed_material_assumption(self):
        ledger = [dict(self.ledger[0], origin="inference", source_quote="", material_assumption=True)]
        with self.assertRaisesRegex(ValueError, "未澄清"):
            validate_requirement_ledger({"requirement_ledger": ledger}, self.nodes, self.user_request)

    def test_accepts_material_assumption_only_when_user_clarifies_it(self):
        clarification = {"question": "Should the system work offline?", "answer": "Yes, offline only."}
        offline_criteria = ["The system works offline."]
        offline_nodes = [SimpleNamespace(acceptance_criteria=offline_criteria)]
        ledger = [dict(
            self.ledger[0],
            requirement="The system works offline.",
            origin="clarification",
            source_quote="offline only",
            acceptance_criteria=offline_criteria,
            material_assumption=True,
        ), dict(
            self.ledger[0],
            id="R2",
            origin="user_request",
            source_quote="team booking",
            acceptance_criteria=["The team can make bookings."],
        )]
        offline_nodes = [SimpleNamespace(acceptance_criteria=[
            *offline_criteria,
            "The team can make bookings.",
        ])]
        self.assertEqual(
            validate_requirement_ledger(
                {"requirement_ledger": ledger}, offline_nodes, self.user_request, [clarification]
            ),
            tuple(ledger),
        )


if __name__ == "__main__":
    unittest.main()
