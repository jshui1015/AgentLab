import os,unittest
from src.evaluation.browser_acceptance import check_browser
@unittest.skipUnless(os.getenv("AGENTLAB_EXTENDED_DOCKER_TESTS")=="1","Real offline browser")
class FormAssignmentTests(unittest.TestCase):
    def test_fill_preserves_value_for_native_select_and_text(self):
        result=check_browser({"index.html":'<select id="room"><option value="1">One</option><option value="2">Two</option></select><input id="name">'},
            {"path":"/","steps":[{"action":"fill","selector":"#room","value":"2"},
             {"action":"assert_value","selector":"#room","value":"2"},
             {"action":"fill","selector":"#name","value":"Alice"},
             {"action":"assert_value","selector":"#name","value":"Alice"}]},kind="static",entry="index.html")
        self.assertTrue(result['success'],result)

    def test_failed_feature_probe_does_not_change_behavior_start_page(self):
        result=check_browser({"index.html":'<h1>Home</h1>',"form.html":'<h1>Form</h1><input id="name">'},
            {"path":"/form.html","steps":[{"action":"fill","selector":"#name","value":"Alice"},
             {"action":"assert_value","selector":"#name","value":"Alice"}]},kind="static",entry="index.html",
            feature_entries=[{"name":"Missing","path":"/missing.html","purpose":"Missing feature","visible_text":["Missing"],"implementation_files":["index.html"]}])
        self.assertFalse(result['success'],result)
        self.assertFalse(result['features'][0]['passed'],result)
        self.assertEqual(len(result['steps']),2,result)
        self.assertTrue(all(step['passed'] for step in result['steps']),result)
