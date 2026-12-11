import json,unittest
from pathlib import Path
from unittest.mock import patch
from tests import test_application_runs as application_cases
from src.application import runs

class ExternalRoutingTests(unittest.TestCase):
 setUp=application_cases.ApplicationRunTests.setUp
 runtime=application_cases.ApplicationRunTests.runtime
 def configure(self,extra):
  self.plan=self.plan.replace('report.md','app.py')
  raw=json.loads(self.task_path.read_text());raw.update(outputs=['app.py'],**extra)
  self.task_path.write_text(json.dumps(raw))
 def test_fixed_cli_failure_overrides_model_success_and_blocks_publication(self):
  self.configure({'behavior_check':'stats_json_cli'})
  with self.runtime(output='app.py'),patch('src.evaluation.cli_acceptance.check_cli',return_value={'success':False,'feedback':'Independent sum is incorrect','infrastructure_error':False}) as check:
   result=runs.start_run(self.task_path,max_revisions=0)
  check.assert_called_once()
  self.assertEqual(result['status'],'FAILED',result)
  self.assertFalse((Path(result['workspace'])/'app.py').exists())
  self.assertIn('Independent sum',result['results']['review']['feedback'])
 def test_browser_failure_overrides_model_success_and_persists_contract(self):
  config={'entry':'app.py','framework':'python_http','path':'/','steps':[{'action':'assert_text','selector':'#count','value':'1'}]}
  self.configure({'browser_checks':config})
  with self.runtime(output='app.py'),patch('src.evaluation.browser_acceptance.check_browser',return_value={'success':False,'error':'Chart is stale','infrastructure_error':False}) as check:
   result=runs.start_run(self.task_path,max_revisions=0)
  check.assert_called_once()
  self.assertEqual(result['status'],'FAILED',result)
  self.assertFalse((Path(result['workspace'])/'app.py').exists())
  self.assertEqual(runs.read_run_checkpoint(result['run_id'])['metadata']['task']['browser_checks'],config)

 def test_missing_required_browser_contract_blocks_publication(self):
  self.configure({})
  with self.runtime(output='app.py'),patch('src.evaluation.browser_contract.required',return_value=True):
   result=runs.start_run(self.task_path,max_revisions=0)
  self.assertEqual(result['status'],'FAILED')
  self.assertFalse((Path(result['workspace'])/'app.py').exists())
  self.assertEqual(result['results']['review']['browser_planning']['status'],'UNVERIFIED')
  self.assertIn('Browser acceptance contract incomplete',result['results']['review']['feedback'])
