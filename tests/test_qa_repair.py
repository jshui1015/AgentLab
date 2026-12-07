import unittest
from src.evaluation.qa_repair import validate_change

class QARepairTests(unittest.TestCase):
    def test_scope_repair_preserves_assertion(self):
        validate_change('def test_rows():\n assert "Alex" not in html\n',
                        'def test_rows():\n assert "Alex" not in table\n')

    def test_removed_case_or_assertion_rejected(self):
        for source in ['pass', 'def test_rows():\n pass',
                       'import unittest\n@unittest.skip("ignore")\ndef test_rows():\n assert True']:
            with self.subTest(source=source), self.assertRaises(ValueError):
                validate_change('def test_rows():\n assert actual == expected', source)

    def test_assertions_cannot_move_between_cases(self):
        before = "def test_a():\n assert actual == expected\ndef test_b():\n assert other == expected"
        after = "def test_a():\n pass\ndef test_b():\n assert other == expected\n assert actual == expected"
        with self.assertRaisesRegex(ValueError, 'from a test case'):
            validate_change(before, after)

    def test_same_named_cases_in_distinct_classes_preserved(self):
        before = "class A:\n def test_result(self):\n  assert actual == expected\nclass B:\n def test_result(self):\n  assert other == expected"
        after = "class A:\n def test_result(self):\n  pass\nclass B:\n def test_result(self):\n  assert other == expected\n  assert actual == expected"
        with self.assertRaisesRegex(ValueError, 'from a test case'):
            validate_change(before, after)

    def test_constant_assertions_cannot_replace_behavior_checks(self):
        for after in ["def test_result():\n assert True", "def test_result():\n self.assertEqual(1, 1)"]:
            with self.subTest(after=after), self.assertRaisesRegex(ValueError, 'constant-only'):
                validate_change("def test_result():\n assert actual == expected", after)

    def test_contract_fingerprint_changes_when_acceptance_changes(self):
        from types import SimpleNamespace
        from src.evaluation.qa_repair import contract_fingerprint
        task=SimpleNamespace(goal="Build report",output_files=["report.md"],feature_entries=[])
        original=contract_fingerprint(task,{"requirement_ledger":[{"id":"R1","requirement":"sum"}]},"final")
        changed=contract_fingerprint(task,{"requirement_ledger":[{"id":"R1","requirement":"average"}]},"final")
        self.assertNotEqual(original,changed)
        self.assertNotEqual(original,contract_fingerprint(task,{"requirement_ledger":[{"id":"R1","requirement":"sum"}]},"local"))
