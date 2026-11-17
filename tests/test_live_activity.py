import unittest

from src.orchestration.activity import ActivityEvent, activity_step, observe_activity
from src.ui.gradio_app import _request_description
from src.ui.live_activity import LiveActivity


class LiveActivityTests(unittest.TestCase):
    def test_current_action_takes_priority_and_completed_rows_collapse(self):
        feed = LiveActivity()
        feed.add(ActivityEvent("research", "node", "running", 10))
        feed.add(ActivityEvent("Reading sources.md", "action", "running", 30))
        self.assertEqual(feed.chat_label("Preparing"), "Reading sources.md")

        feed.add(ActivityEvent("Reading sources.md", "action", "succeeded", elapsed=0.02))
        self.assertEqual(feed.chat_label("Preparing"), "research")
        panel = feed.render(running=True)
        self.assertLess(panel.index("research"), panel.index("Recent activity"))
        self.assertEqual(panel.count("Reading sources.md"), 1)
        self.assertIn("0.02 s", panel)

        feed.add(ActivityEvent("Approval required", "node", "waiting"))
        self.assertEqual(feed.chat_label("Preparing"), "Preparing")
        self.assertIn("Needs input", feed.render())
        self.assertNotIn('activity-state--running', feed.render())

    def test_parallel_and_nested_activity_keeps_the_other_action_visible(self):
        feed = LiveActivity()
        feed.add(ActivityEvent("first worker", 1, "running", 30))
        feed.add(ActivityEvent("second worker", 2, "running", 30))
        with observe_activity(feed.add):
            with activity_step("model request"):
                self.assertEqual(len(feed.current()), 3)
                self.assertEqual(feed.chat_label("Preparing"), "second worker")
        self.assertEqual([event.key for event in feed.current()], [2, 1])

    def test_model_requests_do_not_take_over_task_activity(self):
        feed = LiveActivity()
        feed.add(ActivityEvent("Writing report.md", "write", "running"))
        with observe_activity(feed.add):
            with activity_step("Requesting a structured response from DeepSeek", category="model"):
                self.assertEqual(feed.chat_label("Preparing"), "Writing report.md")
        self.assertNotIn("DeepSeek", feed.render(running=True))
        self.assertFalse(feed.history)

    def test_activity_escapes_user_paths_and_translates_existing_approval(self):
        feed = LiveActivity()
        feed.add(ActivityEvent("<b>example.md</b>", "file", "running"))
        self.assertIn("&lt;b&gt;example.md&lt;/b&gt;", feed.render(running=True))
        request = dict(kind="approval", question='是否批准执行 write_file？参数：{"path":"deck.html"}')
        self.assertEqual(_request_description(request), 'Approve write_file? Parameters: {"path":"deck.html"}')
