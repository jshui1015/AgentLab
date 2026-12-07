import json
import unittest
from src.orchestration.artifacts import complete_planned_inputs
from src.orchestration.models import AgentProfile
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import parse_plan
from src.evaluation.browser_contract import validate,requires_producer_rework

class HandoffTests(unittest.TestCase):
 def test_split_frontend_and_transitive_backend_without_unrelated_files(self):
  registry=AgentRegistry();registry.register(AgentProfile('coder','coder',('coder',)))
  def node(identity,deps,outputs):
   return dict(id=identity,goal=identity,capability='coder',dependencies=deps,inputs=[],outputs=outputs,acceptance_criteria=['correct'])
  nodes=parse_plan(json.dumps({'subtasks':[node('backend',[],['app.py','models.py']),node('frontend',['backend'],['templates/index.html','static/style.css']),node('other',[],['unrelated.py']),node('tests',['frontend'],['test_app.py'])]}),'task',registry)
  complete_planned_inputs(nodes,coder_ids={'coder'})
  test=nodes[-1]
  self.assertEqual(set(test.input_files),{'app.py','models.py','templates/index.html','static/style.css'})
  self.assertEqual(set(test.dependencies),{'frontend','backend'})

class BrowserRoutingTests(unittest.TestCase):
 def config(self):
  return {'entry':'app.py','framework':'flask','steps':[
   {'action':'api_request','selector':'body','url':'/records','method':'POST','body':{}},
   {'action':'assert_number','selector':'#kpi','value':2},
   {'action':'capture','selector':'#chart','name':'old'},
   {'action':'click','selector':'#filter'},
   {'action':'assert_number','selector':'#kpi','value':1},
   {'action':'assert_changed','selector':'#chart','name':'old'}]}
 def test_stale_fixture_requires_explicit_page_synchronization(self):
  config=self.config()
  with self.assertRaisesRegex(ValueError,'synthetic API fixture'):validate(config,('app.py',),data_required=True)
  config['steps'].insert(1,{'action':'reload','selector':'body'})
  validate(config,('app.py',),data_required=True)
 def test_live_update_check_does_not_allow_hidden_reload(self):
  config=self.config();config['steps'][0]['ui_effect']='live_update'
  validate(config,('app.py',),data_required=True)
  self.assertNotIn('reload',[step['action'] for step in config['steps']])
 def test_contract_errors_are_not_business_rework_or_success(self):
  self.assertFalse(requires_producer_rework({'success':False,'failure_kind':'contract'}))
  self.assertFalse(requires_producer_rework({'success':False,'infrastructure_error':True}))
  self.assertTrue(requires_producer_rework({'success':False,'failure_kind':'application'}))


import os
@unittest.skipUnless(os.getenv('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Offline Chromium Docker')
class BrowserDiagnosticsTests(unittest.TestCase):
 def run_plan(self,step):
  from src.evaluation.browser_acceptance import check_browser
  source="from flask import Flask\napp=Flask(__name__)\n@app.get('/')\ndef index():return \"<input name='date' value='first'><span id='kpi'>1</span>\"\n@app.get('/api/value')\ndef value():return {'count': 2}\n"
  return check_browser({'app.py':source},{'steps':[step]},kind='flask',entry='app.py')
 def test_missing_numeric_selector_is_contract_failure(self):
  report=self.run_plan({'action':'assert_number','selector':'#missing','value':2})
  self.assertFalse(report['success'],report)
  self.assertEqual(report.get('failure_kind'),'contract',report)
  self.assertIn('matched 0',str(report))
 def test_filter_mismatch_is_contract_failure(self):
  report=self.run_plan({'action':'assert_api_match','selector':'#kpi','url':'/api/value?date=second','field':'count','value':2})
  self.assertFalse(report['success'],report)
  self.assertEqual(report.get('failure_kind'),'contract',report)
  self.assertIn('visible UI value',str(report))
 def test_wrong_numeric_ui_remains_application_failure(self):
  report=self.run_plan({'action':'assert_number','selector':'#kpi','value':2})
  self.assertFalse(report['success'],report)
  self.assertEqual(report.get('failure_kind'),'application',report)
