import os,unittest
from src.evaluation.browser_acceptance import validate_plan,check_browser
from src.evaluation.browser_oracles import calculate
from src.evaluation.browser_contract import validate

class OracleTests(unittest.TestCase):
 def step(self,value=450):
  return {'action':'assert_number','selector':'#minutes','value':value,'calculation':{'sum':[{'minutes_between':['09:00','11:00']},120,60,150]}}
 def test_cancelled_hour_cannot_be_added_to_declared_active_terms(self):
  validate_plan({'steps':[self.step()]})
  with self.assertRaisesRegex(ValueError,'450.*510'):validate_plan({'steps':[self.step(510)]})
 def test_closed_arithmetic_handles_scaled_totals(self):
  self.assertEqual(calculate({'divide':[{'sum':[120,120,60,150]},60]}),7.5)
 def test_malicious_unbounded_and_nonfinite_calculations_rejected(self):
  for value in [{'eval':['os.system(x)']},{'divide':[1,0]},{'sum':[float('inf')]},{'sum':[1]*33},{'minutes_between':['11:00','09:00']}]:
   with self.assertRaises((ValueError,TypeError)):calculate(value)
  deep=1
  for i in range(8):deep={'sum':[deep]}
  with self.assertRaisesRegex(ValueError,'depth'):calculate(deep)
 def test_api_only_checks_do_not_replace_ui_acceptance(self):
  config={'framework':'flask','entry':'app.py','steps':[{'action':'assert_api_value','selector':'body','url':'/api','field':'count','value':1}]*2}
  config['steps'].insert(0,{'action':'api_request','selector':'body','url':'/records','method':'POST'})
  with self.assertRaisesRegex(ValueError,'Dashboard acceptance'):validate(config,('app.py',),data_required=True)
 def test_api_only_checks_validate_fields_and_finite_expectations(self):
  step={'action':'assert_api_value','selector':'body','url':'/api','field':'count','value':1}
  validate_plan({'steps':[step]})
  for bad in [{'field':''},{'url':'https://example.com'},{'value':float('nan')}]:
   with self.assertRaises(ValueError):validate_plan({'steps':[step|bad]})


 def test_operand_budget_and_overflow_are_bounded(self):
  with self.assertRaisesRegex(ValueError,'budget'):calculate({'sum':[{'sum':[1]*32}]*10})
  with self.assertRaisesRegex(ValueError,'finite'):calculate({'sum':[1e308,1e308]})
 def test_focused_planner_repairs_arithmetic_before_execution(self):
  import copy,json,tempfile
  from pathlib import Path
  from src.evaluation.browser_planning import prepare
  from src.llm.scripted import ScriptedClient
  from src.orchestration.models import Task
  good={'entry':'index.html','framework':'static','steps':[self.step(),{'action':'capture','selector':'#chart','name':'before'},{'action':'click','selector':'#filter'},{'action':'assert_number','selector':'#minutes','value':120,'calculation':{'minutes_between':['09:00','11:00']}},{'action':'assert_changed','selector':'#chart','name':'before'}]}
  bad=copy.deepcopy(good);bad['steps'][0]['value']=510
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);result=prepare(Task('Dashboard',root,output_files=('index.html',)),ScriptedClient([json.dumps(bad),json.dumps(good)]),{'index.html':'<span id="minutes">450</span>'},directory=root/'failures')
   self.assertEqual(result,good)
   evidence=json.loads(next((root/'failures').glob('*.json')).read_text(encoding='utf-8'))
   self.assertIn('450',evidence['error']);self.assertIn('510',evidence['error'])

@unittest.skipUnless(os.getenv('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Offline Chromium Docker')
class OracleBrowserTests(unittest.TestCase):
 def test_api_only_assertion_does_not_read_entire_body_as_number(self):
  source="from flask import Flask\napp=Flask(__name__)\n@app.get('/')\ndef index():return '<p>Other numbers 123 456</p>'\n@app.get('/api')\ndef api():return {'count':450}\n"
  step={'action':'assert_api_value','selector':'body','url':'/api','field':'count','value':450,'calculation':{'sum':[120,120,60,150]}}
  self.assertTrue(check_browser({'app.py':source},{'steps':[step]},kind='flask',entry='app.py')['success'])
  step['value']=510;step['calculation']={'sum':[120,120,60,150,60]}
  result=check_browser({'app.py':source},{'steps':[step]},kind='flask',entry='app.py')
  self.assertFalse(result['success'],result)
  self.assertIn('API value differs',str(result))
