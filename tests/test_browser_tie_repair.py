import unittest

from src.evaluation.browser_planning import is_tie_ambiguity_failure, validate_tie_replan


def _base_contract():
    return {
        "entry": "app.py",
        "framework": "flask",
        "path": "/book",
        "steps": [
            {"action": "fill", "selector": "#room", "value": "Alpha"},
            {"action": "submit_fixture", "selector": "button[type=submit]"},
            {"action": "click", "selector": "a[href='/dashboard']"},
            {"action": "assert_number", "selector": "#total", "value": 1, "calculation": 1},
            {"action": "capture", "selector": "#chart", "name": "c", "mode": "screenshot"},
            {"action": "click", "selector": "#filter"},
            {"action": "assert_changed", "selector": "#chart", "name": "c", "mode": "screenshot"},
            {"action": "assert_text", "selector": "#summary-least-used", "value": "Delta"},
        ],
    }


class BrowserTieRepairTests(unittest.TestCase):
    def test_detects_single_assert_text_value_mismatch_as_tie_ambiguity(self):
        behavior = {
            "success": False,
            "infrastructure_error": False,
            "features": [{"path": "/dashboard", "passed": True}],
            "steps": [
                {"step": 1, "action": "assert_number", "passed": True},
                {
                    "step": 2,
                    "action": "assert_text",
                    "passed": False,
                    "error": "Locator expected to contain text 'Delta'\nActual value: Cascade",
                },
            ],
        }
        self.assertTrue(is_tie_ambiguity_failure(behavior))

    def test_numeric_kpi_or_feature_failure_is_not_tie_ambiguity(self):
        numeric_fail = {
            "success": False,
            "features": [{"path": "/dashboard", "passed": True}],
            "steps": [{"step": 1, "action": "assert_number", "passed": False, "error": "UI KPI 0 differs from expected 1"}],
        }
        self.assertFalse(is_tie_ambiguity_failure(numeric_fail))
        feature_fail = {
            "success": False,
            "features": [{"path": "/dashboard", "passed": False}],
            "steps": [{"step": 1, "action": "assert_text", "passed": False, "error": "expected to contain text 'Delta'\nActual value: Cascade"}],
        }
        self.assertFalse(is_tie_ambiguity_failure(feature_fail))

    def test_validate_tie_replan_allows_breaking_tie_while_preserving_kpis(self):
        before = _base_contract()
        after = _base_contract()
        after["steps"].insert(2, {"action": "submit_fixture", "selector": "button[type=submit]"})
        after["steps"][-1] = {"action": "assert_text", "selector": "#summary-least-used", "value": "Cascade"}
        validate_tie_replan(before, after, allowed_paths=["/book", "/dashboard"])

    def test_validate_tie_replan_rejects_dropping_numeric_or_chart_checks(self):
        before = _base_contract()
        dropped_kpi = _base_contract()
        dropped_kpi["steps"] = [s for s in dropped_kpi["steps"] if s["action"] != "assert_number"]
        with self.assertRaisesRegex(ValueError, "numeric KPI"):
            validate_tie_replan(before, dropped_kpi)

        dropped_chart = _base_contract()
        dropped_chart["steps"] = [s for s in dropped_chart["steps"] if s["action"] != "assert_changed"]
        with self.assertRaisesRegex(ValueError, "chart"):
            validate_tie_replan(before, dropped_chart)

        dropped_write = _base_contract()
        dropped_write["steps"] = [s for s in dropped_write["steps"] if s["action"] != "submit_fixture"]
        with self.assertRaisesRegex(ValueError, "fixture write"):
            validate_tie_replan(before, dropped_write)


if __name__ == "__main__":
    unittest.main()
