import unittest
from unittest.mock import patch
from src.ui.error_cards import render_error_cards
from src.ui.trace_panel import trace_view

def failure(**changes):
    item={"id":"example","kind":"tool","name":"run_python","status":"FAILED",
          "started_at":100,"ended_at":101.5,
          "data":{"subtask_id":"qa-final","actor_id":"qa","attempt":2,
                  "path":"verification_tests/test_result.py",
                  "error":"AssertionError: expected 1 booking, got 2"}}
    item.update(changes)
    return item

class ErrorCardTests(unittest.TestCase):
    def test_useful_reason_identity_file_and_collapsed_details(self):
        text=render_error_cards({"errors":[failure()]})
        for value in ["qa-final","qa","Attempt","2","run_python","test_result.py",
                      "expected 1 booking, got 2","1.50 s","Technical details"]:
            self.assertIn(value,text)
        self.assertIn("<details>",text)
        self.assertNotIn("<details open",text)
    def test_untrusted_strings_are_escaped_and_credentials_masked(self):
        item=failure(name='<script>alert(1)</script>')
        item["data"]["error"]='<img src=x onerror=alert(1)> Bearer fixture-secret'
        text=render_error_cards({"errors":[item]})
        self.assertNotIn("<script>",text)
        self.assertNotIn("<img",text)
        self.assertIn("&lt;script&gt;",text)
        self.assertNotIn("fixture-secret",text)
    def test_historical_failure_not_presented_as_current_failure(self):
        text=render_error_cards({"errors":[failure()],"node_states":{"qa-final":{"status":"SUCCEEDED"}}})
        self.assertIn("Earlier failure",text)
        self.assertIn("node now succeeded",text)
        current=render_error_cards({"errors":[failure()],"node_states":{"qa-final":{"status":"RUNNING"}}})
        self.assertNotIn("node now succeeded",current)
    def test_interrupted_duration_and_metadata_only_reason(self):
        item=failure(status="INTERRUPTED")
        item["data"]={"duration_unknown":True,"error":{"chars":99,"sha256":"hash"}}
        text=render_error_cards({"errors":[item]})
        self.assertIn("Execution interrupted",text)
        self.assertIn("Duration:</b> Unknown",text)
        self.assertNotIn("1.50 s",text)
        self.assertIn("No detailed error message",text)
    def test_empty_legacy_and_large_histories(self):
        self.assertIn("Older runs",render_error_cards({}))
        self.assertIn("No failures recorded",render_error_cards({"observations":[{}]}))
        text=render_error_cards({"errors":[failure(started_at=i) for i in range(70)]})
        self.assertIn("70 failure records",text)
        self.assertIn("showing the latest 50",text)
        self.assertEqual(text.count("<article "),50)
    def test_trace_callback_keeps_raw_errors_but_returns_cards(self):
        data={"metrics":{"status":"FAILED"},"model_calls":1,"trace_id":"a"*32,"pending_exports":0,
              "observations":[failure()],"input_tokens":{},"output_tokens":{},
              "dependencies":{},"errors":[failure()]}
        with patch("src.application.traces.get_run_trace",return_value=data):
            summary,rows,cards,details,visual=trace_view("a"*32)
        self.assertIn("Tool execution failed",cards)
        self.assertEqual(details["errors"],[failure()])
        self.assertEqual(len(rows),1)
