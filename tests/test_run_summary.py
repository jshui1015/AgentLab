import unittest
from src.ui.run_summary import render_run_summary,_duration

class RunSummaryTests(unittest.TestCase):
    def data(self):
        return {"trace_id":"abc123","model_calls":22,"pending_exports":85,"exporter":"none",
                "metrics":{"status":"SUCCEEDED","node_count":3,"succeeded_node_count":3,
                "revision_count":1,"total_elapsed_seconds":148.3,
                "active_elapsed_seconds":96.9,"human_wait_elapsed_seconds":51.4}}
    def test_status_and_official_metrics_are_readable(self):
        text=render_run_summary(self.data())
        for value in ["Completed","Total time","2m 28.3s","Active execution","1m 36.9s",
                      "Human wait","51.4 s","Model requests","22","Rework rounds","3 / 3"]:
            self.assertIn(value,text)
        self.assertNotIn(">SUCCEEDED<",text)
    def test_trace_and_export_are_collapsed_and_disabled_not_pending(self):
        text=render_run_summary(self.data())
        self.assertIn("<details><summary>Trace information",text)
        self.assertIn("abc123",text)
        self.assertIn("external export disabled",text)
        self.assertNotIn("85 records pending",text)
        self.assertNotIn("<details open",text)
    def test_enabled_export_and_safe_link(self):
        d=self.data();d.update(exporter="langfuse",external_url="https://cloud.langfuse.com/project/test/traces/test")
        text=render_run_summary(d)
        self.assertIn("85 records pending export",text)
        self.assertIn("Open Langfuse trace",text)
        d["external_url"]="javascript:alert(1)"
        self.assertNotIn("javascript:",render_run_summary(d))
    def test_missing_legacy_metrics_do_not_look_like_zero(self):
        text=render_run_summary({"metrics":{"status":"RUNNING"}})
        self.assertIn("Running",text)
        self.assertIn("N/A",text)
        self.assertNotIn("0 / 0",text)
    def test_untrusted_metadata_is_escaped(self):
        text=render_run_summary({"trace_id":"<script>bad()</script>","metrics":{"status":"<img src=x>"}})
        self.assertNotIn("<script>",text)
        self.assertNotIn("<img",text)
        self.assertIn("&lt;script&gt;",text)
    def test_duration_rounding_at_minute_boundary(self):
        self.assertEqual(_duration(119.99),"2m 00.0s")
        self.assertEqual(_duration(None),"N/A")
        self.assertEqual(_duration(0),"0.0 s")
