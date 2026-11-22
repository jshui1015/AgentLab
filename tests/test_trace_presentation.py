import copy
import unittest
from src.ui.error_cards import render_error_cards, summarize_error
from src.ui.trace_presentation import node_key, retry_recovered
from src.ui.trace_visual import render_trace_visual, _nodes, _id

class TracePresentationTests(unittest.TestCase):
    def pair(self):
        failed={"id":"failed","parent_id":"protocol","kind":"generation","name":"deepseek request",
                "status":"FAILED","started_at":1,"ended_at":2,
                "data":{"actor_id":"lead","model":"deepseek-flash","provider":"deepseek","attempt":None,
                        "input":{"sha256":"same-request"},"error":"[SSL: UNEXPECTED_EOF_WHILE_READING]"}}
        passed=copy.deepcopy(failed);passed.update(id="success",status="SUCCEEDED",started_at=3,ended_at=4)
        passed["data"].pop("error")
        return failed,passed
    def test_internal_planning_marker_only_in_task_call_group(self):
        failed,_=self.pair();failed["data"]["subtask_id"]="__planning__"
        d={"dependencies":{"impl":[],"qa":["impl"]},
           "observations":[failed,{"kind":"event","data":{"subtask_id":"__planning__"},"started_at":0}]}
        self.assertEqual(set(_nodes(d)),{"impl","qa"})
        html=render_trace_visual(d)
        self.assertIn('id="'+_id(None)+'"',html)
        self.assertNotIn('href="#'+_id("__planning__")+'"',html)
        self.assertIn("Task / planning",html)
    def test_explicitly_planned_internal_looking_name_is_not_hidden(self):
        d={"dependencies":{"__planning__":[]}}
        self.assertEqual(node_key(d,"__planning__"),"__planning__")
        self.assertIn('href="#'+_id("__planning__")+'"',render_trace_visual(d))
    def test_matching_transport_retry_marks_recovered_without_changing_raw_status(self):
        failed,passed=self.pair();d={"observations":[failed,passed],"errors":[failed]}
        self.assertTrue(retry_recovered(d,failed))
        html=render_error_cards(d)
        self.assertIn("Recovered by retry",html)
        self.assertIn("TLS/SSL",html)
        self.assertIn("RECOVERED BY RETRY",render_trace_visual(d))
        self.assertEqual(failed["status"],"FAILED")
    def test_unrelated_later_success_is_not_claimed_as_retry(self):
        failed,passed=self.pair()
        for edit in ["parent","digest","actor","attempt"]:
            other=copy.deepcopy(passed)
            if edit=="parent":other["parent_id"]="unrelated"
            elif edit=="digest":other["data"]["input"]["sha256"]="other-request"
            elif edit=="actor":other["data"]["actor_id"]="other-agent"
            else:other["data"]["attempt"]=2
            d={"observations":[failed,other],"errors":[failed]}
            with self.subTest(edit=edit):
                self.assertFalse(retry_recovered(d,failed))
                self.assertNotIn("Recovered by retry",render_error_cards(d))
    def test_task_success_without_matching_retry_is_labelled_only_historical(self):
        failed,_=self.pair()
        d={"metrics":{"status":"SUCCEEDED"},"errors":[failed],"observations":[failed]}
        html=render_error_cards(d)
        self.assertIn("task now succeeded",html)
        self.assertIn("specific successful retry was not identified",html)
        self.assertNotIn("Recovered by retry",html)
    def test_a_later_failed_retry_does_not_resolve_error(self):
        failed,other=self.pair();other["status"]="FAILED"
        self.assertFalse(retry_recovered({"observations":[failed,other]},failed))
    def test_assertion_summary_retains_full_record_only_in_disclosure(self):
        raw=("FAIL: test_seed_items_visible (__main__.EquipmentTests.test_seed_items_visible)\n"
             "Traceback (most recent call last):\n"
             "  File \"/workspace/test.py\", line 59\n"
             "    self.assertEqual(html.count('Available'), 5)\n"
             "AssertionError: 6 != 5\nRan 10 tests\nFAILED (failures=1)")
        summary=summarize_error(raw,"tool")
        self.assertEqual(summary,"Test test_seed_items_visible failed. AssertionError: 6 != 5")
        failed,_=self.pair();failed["kind"]="tool";failed["data"]["error"]=raw
        html=render_error_cards({"errors":[failed]})
        visible=html.split('<p class="trace-error-message">',1)[1].split("</p>",1)[0]
        self.assertNotIn("Traceback",visible)
        self.assertIn("Recorded error output",html)
        self.assertIn("Traceback",html)
    def test_short_messages_and_long_fallback_summaries(self):
        self.assertEqual(summarize_error("Missing module: flask"),"Missing module: flask")
        self.assertLessEqual(len(summarize_error("x"*1000)),320)
    def test_diagram_link_style_is_local_and_not_underlined(self):
        text=render_trace_visual({"dependencies":{"dev":[]}})
        self.assertIn('text-decoration:none',text)
        self.assertIn('.dag-node:focus rect',text)
