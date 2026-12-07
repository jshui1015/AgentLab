import unittest
from copy import deepcopy
from src.evaluation.browser_planning import validate_selector_repair
class BrowserTestRepairTests(unittest.TestCase):
    def test_selector_scope_can_be_corrected(self):
        a={"path":"/dashboard","steps":[{"action":"assert_number","selector":"#summary","value":3}]}
        b=deepcopy(a);b['steps'][0]['selector']='#count'
        validate_selector_repair(a,b)
    def test_values_cases_and_fixture_changes_rejected(self):
        a={"path":"/dashboard","steps":[{"action":"assert_number","selector":"#summary","value":3}]}
        for b in [{"path":"/dashboard","steps":[]},{"path":"/dashboard","steps":[{"action":"assert_number","selector":"#count","value":0}]}]:
            with self.assertRaises(ValueError):validate_selector_repair(a,b)

    def test_initial_path_must_be_a_declared_feature(self):
        a={"path":"/","steps":[{"action":"assert_number","selector":"#count","value":3}]}
        b=deepcopy(a);b['path']='/dashboard'
        with self.assertRaisesRegex(ValueError,'undeclared'):validate_selector_repair(a,b)
        validate_selector_repair(a,b,allowed_paths=['/dashboard'])

    def test_fixture_navigation_preserves_all_original_checks(self):
        a={"path":"/dashboard","steps":[{"action":"fill","selector":"#room","value":"1"},{"action":"submit_fixture","selector":"button"},{"action":"assert_number","selector":"#count","value":1}]}
        b=deepcopy(a);b['path']='/book';b['steps'].insert(2,{"action":"click","selector":'a[href="/dashboard"]'})
        validate_selector_repair(a,b,allowed_paths=['/book','/dashboard'])
        b['steps'][-1]['value']=0
        with self.assertRaises(ValueError):validate_selector_repair(a,b,allowed_paths=['/book','/dashboard'])

    def test_source_routes_do_not_include_remote_or_dynamic_templates(self):
        from src.evaluation.browser_planning import navigation_paths
        routes=navigation_paths({'app.py':"@app.route('/')\ndef home(): pass\n@app.route('/book')\ndef book(): pass\n@app.route('/rooms/<int:id>')\ndef room(): pass",'templates/a.html':'<a href="https://evil.test">x</a>'})
        self.assertEqual(routes,['/','/book'])

    def test_arbitrary_navigation_and_deleting_fixtures_rejected(self):
        a={"path":"/dashboard","steps":[{"action":"submit_fixture","selector":"button"}]}
        for steps in [[],[{"action":"click","selector":'a[href="https://evil.test"]'},*a['steps']]]:
            b=deepcopy(a);b['steps']=steps
            with self.assertRaises(ValueError):validate_selector_repair(a,b,allowed_paths=['/'])
