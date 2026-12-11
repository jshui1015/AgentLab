import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application import conversation_service as service
from src.application import delivery_view
from src.storage.conversation_store import ConversationStore
from src.ui.gradio_app import _immediate_acknowledgement
from src.ui.polling import is_stale_callback, ui_state_token


class ConversationUXImprovementsTests(unittest.TestCase):
    def test_immediate_acknowledgement_localized(self):
        self.assertIn("已收到", _immediate_acknowledgement("帮我做一个会议室预约系统"))
        self.assertIn("Received", _immediate_acknowledgement("Build a booking app"))

    def test_stale_ui_callback_guard(self):
        cur = ui_state_token("group:c1", 5, "b" * 32)
        self.assertFalse(is_stale_callback(ui_state_token("group:c1", 5, "b" * 32), cur))
        self.assertTrue(is_stale_callback(ui_state_token("group:c0", 5, "b" * 32), cur))
        self.assertTrue(is_stale_callback(ui_state_token("group:c1", 4, "b" * 32), cur))
        self.assertTrue(is_stale_callback(ui_state_token("group:c1", 5, "a" * 32), cur))

    def test_delivery_version_choices_lists_history_under_stable_id(self):
        r1, r2 = "1" * 32, "2" * 32
        fake_ctx = {
            "delivery_id": "del-1",
            "source_run_id": r2,
            "versions": [
                {"run_id": r1, "deployment_status": "STOPPED", "url": None},
                {"run_id": r2, "deployment_status": "RUNNING", "url": "http://127.0.0.1:45162/"},
            ],
        }
        with patch.object(delivery_view, "context", return_value=fake_ctx):
            choices, selected = delivery_view.version_choices(r2)
        self.assertEqual(selected, r2)
        self.assertEqual(len(choices), 2)
        self.assertIn("v1", choices[0][0])
        self.assertEqual(choices[0][1], r1)
        self.assertIn("latest", choices[1][0])
        self.assertEqual(choices[1][1], r2)

    def test_interaction_metrics_aggregates_routing_clarifications_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = ConversationStore(Path(tmp) / "state.sqlite")
            db.receive("group:c1", "m1", "Build booking app")
            db.transition("group:c1", "m1", "RECEIVED", "INTERPRETED", decision={"kind": "new"})
            db.transition("group:c1", "m1", "INTERPRETED", "APPLIED", result={"status": "NEEDS_CLARIFICATION"})
            db.event("group:c1", "m1", "ROUTE_METRICS", {"seconds": 1.5, "model_calls": 1})
            db.event("group:c1", "m2", "ROUTE_METRICS", {"seconds": 2.5, "model_calls": 1})
            db.claim_execution("op-rec-1")
            db.complete_execution("op-rec-1", {"run_id": "3" * 32, "status": "SUCCEEDED"})
            db.event("group:c1", "m2", "RECOVERY_ATTEMPT_STARTED", {"operation": "op-rec-1"})

            with patch.object(service, "store", return_value=db):
                m = service.interaction_metrics("group:c1")
            self.assertEqual(m["received_messages"], 1)
            self.assertEqual(m["clarification_turns"], 1)
            self.assertEqual(m["routing_model_calls"], 2)
            self.assertAlmostEqual(m["avg_routing_seconds"], 2.0)
            self.assertEqual(m["recovery_attempts"], 1)
            self.assertEqual(m["recovery_succeeded"], 1)
            self.assertIn("Recovery: 1/1 succeeded", service.format_interaction_metrics(m))
            self.assertIn("澄清轮次：1", service.format_interaction_metrics(m, chinese=True))


if __name__ == "__main__":
    unittest.main()
