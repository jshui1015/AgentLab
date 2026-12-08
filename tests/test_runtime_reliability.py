import json
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from src.application.deployment_contract import validate_deployment
from src.evaluation.delivery_integrity import check_delivery
from src.orchestration.defect_ledger import update

class ReliabilityTests(unittest.TestCase):
    def test_missing_error_template_fails_with_owner(self):
        result=check_delivery({'app.py':'render("error.html", message="bad")'})
        self.assertFalse(result['success'])
        self.assertEqual(result['defects'][0]['files'],['app.py'])
        self.assertTrue(check_delivery({'app.py':'render("error.html")','templates/error.html':'<p>{{ message }}</p>'})['success'])

    def test_assets_and_inheritance_are_checked_but_routes_and_external_urls_are_not_files(self):
        files={'templates/index.html':'{% extends "base.html" %}<link href="/static/app.css"><a href="/login">Login</a><img src="https://example.com/a.png">',
               'templates/base.html':'<html></html>','static/app.css':'body{}'}
        self.assertTrue(check_delivery(files)['success'])
        del files['static/app.css']
        self.assertFalse(check_delivery(files)['success'])

    def test_deployment_is_validated_and_never_contains_shell_commands(self):
        good=dict(framework='python_http',entry='server.py',port=8091,health_path='/health',data_directory='/data/db')
        self.assertEqual(validate_deployment(good,['server.py']),good)
        for bad in ({'entry':'../server.py'},{'port':True},{'framework':'shell'},{'health_path':'//remote.example/'},{'data_directory':'/etc'},{'command':'rm -rf /'}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):validate_deployment(good|bad,['server.py'])

    def test_claimed_repair_needs_actual_retest_evidence(self):
        ledger={}
        failed={'success':False,'defects':[dict(command='GET /',expected='200',actual='500',files=['app.py'])]}
        update(ledger,'qa',failed,1)
        update(ledger,'qa',{'success':True},2)
        self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
        update(ledger,'qa',{'success':True,'verification_events':[{'action':'run_python','arguments':{'path':'test_http.py'},'result':{'success':True,'output':'1 passed'}}]},3)
        defect=next(iter(ledger.values()))
        self.assertEqual(defect['status'],'RESOLVED')
        self.assertEqual(defect['retest_attempt'],3)
        self.assertEqual(defect['first_attempt'],1)

    def test_structured_control_cannot_select_foreign_target_or_arbitrary_command(self):
        from src.application.app_controls import resolve_intent
        with patch('src.config.load_settings',return_value=Mock(provider='deepseek')), patch('src.orchestration.runtime.create_agent') as create:
            create.return_value.client.complete_json.return_value=json.dumps({'action':'stop','target':'ambiguous'})
            self.assertEqual(resolve_intent('Could you take the other website offline?','current'),'clarify')
            create.return_value.client.complete_json.return_value=json.dumps({'action':'shell','target':'current'})
            with self.assertRaises(ValueError):resolve_intent('Please take the website offline','current')

    def test_unrelated_passing_test_cannot_resolve_named_failed_suite(self):
        ledger={}
        update(ledger,'qa',{'success':False,'defects':[dict(command='python test_registration.py',expected='pass',actual='fail',files=['app.py'])]},1)
        update(ledger,'qa',{'success':True,'verification_events':[{'action':'run_python','arguments':{'path':'test_other.py'},'result':{'success':True}}]},2)
        self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')

    def test_http_acceptance_rejects_external_origins_and_unsupported_operations(self):
        from src.evaluation.http_acceptance import run_checks,validate_steps
        with self.assertRaises(ValueError):run_checks('https://example.com',[{'id':'x'}])
        for step in ({'id':'x','path':'//example.com'},{'id':'x','method':'DELETE'},{'id':'x','shell':'whoami'}):
            with self.subTest(step=step),self.assertRaises(ValueError):validate_steps([step])

    def test_web_task_keeps_model_planning_for_deployment_contract(self):
        from pathlib import Path
        from src.orchestration.models import Task
        from src.orchestration.planning import short_plan
        task=Task('Build an offline HTTPServer web application',Path('.'),output_files=('app.py','templates/index.html'),planning={'scope':'single_coder'})
        self.assertIsNone(short_plan(task))

    def test_fixed_external_acceptance_overrides_model_pass_in_graph(self):
        from tests.test_application_runs import ApplicationRunTests
        from src.application import runs
        fixture=ApplicationRunTests();fixture.setUp()
        try:
            raw=json.loads(fixture.task_path.read_text())
            raw.update(goal='Build a workshop application',outputs=['app.py'],behavior_check='workshop_standard_http')
            fixture.task_path.write_text(json.dumps(raw))
            fixture.plan=fixture.plan.replace('report.md','app.py')
            with fixture.runtime(output='app.py'),patch('src.evaluation.workshop_acceptance.check_workshop',return_value={'success':False,'feedback':'FIFO promotion failed','infrastructure_error':False}) as external:
                result=runs.start_run(fixture.task_path,max_revisions=0)
            self.assertEqual(external.call_count,1,result)
            self.assertEqual(result['status'],'FAILED')
            self.assertFalse((Path(result['workspace'])/'app.py').exists())
        finally:fixture.doCleanups()
