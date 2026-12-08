import os,unittest
from src.evaluation.browser_acceptance import check_browser,validate_plan

BASE="""from flask import Flask,request,jsonify
app=Flask(__name__)
ready=False
@app.get('/')
def index():
 return \"\"\"<input id='date' value='first'><button id='go'>Go</button><span id='kpi'>0</span><div id='chart'>0</div>
<script>async function update(){const d=await (await fetch('/api/value?date='+document.querySelector('#date').value)).json();document.querySelector('#kpi').textContent=VALUE;document.querySelector('#chart').textContent=d.count;}document.querySelector('#go').onclick=update;update();</script>\"\"\"
@app.get('/api/value')
def value():
 if not ready:raise RuntimeError('database initialization missing')
 return jsonify(count=1 if request.args.get('date')=='first' else 2)
@app.post('/api/items')
def create():return jsonify(id=7),201
@app.get('/api/items/<int:item>')
def item(item):return jsonify(id=item)
"""
PLAN={'steps':[
 {'action':'api_request','selector':'body','url':'/api/items','method':'POST','body':{'name':'fixture'},'status':201,'store':'created'},
 {'action':'api_request','selector':'body','url':'/api/items/{created.id}'},
 {'action':'assert_api_match','selector':'#kpi','url':'/api/value?date=first','field':'count','value':1},
 {'action':'capture','selector':'#chart','name':'old'},
 {'action':'fill','selector':'#date','value':'second'},
 {'action':'click','selector':'#go'},
 {'action':'assert_api_match','selector':'#kpi','url':'/api/value?date=second','field':'count','value':2},
 {'action':'assert_changed','selector':'#chart','name':'old'}]}
class ContractSchemaTests(unittest.TestCase):
 def test_external_api_target_and_non_numeric_expectation_are_rejected(self):
  for bad in [{'url':'//evil.example/x'},{'url':'https://evil.example/x'},{'value':'1'}]:
   step=PLAN['steps'][2]|bad
   with self.assertRaises(ValueError):validate_plan({'steps':[step]})

@unittest.skipUnless(os.getenv('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Real Chromium offline Docker')
class BrowserContractTests(unittest.TestCase):
 evidence={}
 def check(self,style,broken=False):
  source=BASE.replace('VALUE','d.overall?.count || 0' if broken else 'd.count')
  if style=='factory':source+='\ndef create_app():\n global ready\n ready=True\n return app\n'
  elif style=='factory_already_called':source+='\ndef create_app():\n global ready\n if ready:raise RuntimeError("factory invoked twice")\n ready=True\n return app\napp=create_app()\n'
  else:source+='\nif __name__=="__main__":\n ready=True\n app.run(port=5678)\n'
  result=check_browser({'app.py':source},PLAN,kind='flask',entry='app.py')
  self.evidence[style+('_broken' if broken else '')]=result
  self.assertEqual(result['success'],not broken,result)
  if broken:self.assertIn('KPI',str(result))
 def test_factory_initialization_and_kpi_contract(self):self.check('factory')
 def test_main_initialization_and_port_adaptation(self):self.check('main')
 def test_module_factory_is_not_called_twice(self):self.check('factory_already_called')
 def test_backend_correct_but_frontend_wrong_is_rejected(self):self.check('factory',True)


class VerifierBrowserRepairTests(unittest.TestCase):
 def test_invalid_inline_browser_plan_is_deferred_to_runtime(self):
  import json,tempfile
  from pathlib import Path
  from src.evaluation.verifier import verify_with_agent
  from src.orchestration.models import Task
  valid={'entry':'index.html','framework':'static','path':'/','steps':PLAN['steps'][2:]}
  invalid={'entry':'/dashboard','framework':'flask','steps':[{'action':'goto','url':'/dashboard'}]}
  class Client:
   calls=0
   def complete(self,messages):
    self.calls+=1
    if self.calls==2:
     assert len(messages)==2
     assert 'Generate ONLY a browser_checks JSON object' in messages[0]['content']
     assert 'index.html' in messages[1]['content']
     return json.dumps(valid)
    return json.dumps({'name':'finish','arguments':{'passed':True,'feedback':'Verified numerical contract','browser_checks':invalid}})
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'index.html').write_text('<div id="kpi">1</div>')
   task=Task('Validate dashboard',root,output_files=('index.html',))
   client=Client();result=verify_with_agent(task,client,evidence={'browser_contract_required':True},max_steps=3)
   self.assertTrue(result['success'],result)
   self.assertNotIn('browser_checks',result)
   self.assertEqual(client.calls,1)
   deferred=[e for e in result['verification_events'] if e.get('action')=='browser_contract_deferred']
   self.assertEqual(len(deferred),1)
   self.assertTrue(deferred[0]['error'])


class BrowserSchemaFeedbackTests(unittest.TestCase):
 def test_all_live_malformed_fields_reported_together(self):
  broken={'steps':[
   {'action':'api_request','url':'/api/dashboard','expected_status':200},
   {'action':'assert_number','selector':'#kpi','value':'1 h'},
   {'action':'goto','url':'/dashboard'}]}
  with self.assertRaises(ValueError) as caught:validate_plan(broken)
  message=str(caught.exception)
  for token in ['steps[0]','expected_status','selector','steps[1]','JSON number','steps[2]','goto']:self.assertIn(token,message)


class FocusedBrowserPlanningTests(unittest.TestCase):
 def test_truncated_contract_uses_larger_output_retry(self):
  import json,tempfile
  from pathlib import Path
  from src.evaluation.browser_planning import prepare
  from src.llm.deepseek import ModelResponseTruncated
  from src.orchestration.models import Task
  good={'entry':'index.html','framework':'static','steps':PLAN['steps'][2:]}
  class Client:
   def __init__(self):self.complete_calls=0;self.retry_calls=0
   def complete_json(self,messages):
    self.complete_calls+=1
    raise ModelResponseTruncated('truncated')
   def retry_truncated_json(self,messages):
    self.retry_calls+=1
    self.retry_instruction=messages[-1]['content']
    return json.dumps(good)
  with tempfile.TemporaryDirectory() as folder:
   task=Task('Dashboard',Path(folder),output_files=('index.html',))
   client=Client()
   result=prepare(task,client,{'index.html':'<div id="kpi">1</div>'},directory=Path(folder)/'failures')
   self.assertEqual(result,good)
   self.assertEqual(client.complete_calls,1)
   self.assertEqual(client.retry_calls,1)
   self.assertIn('browser_checks JSON',client.retry_instruction)

 def test_invalid_contract_is_corrected_without_weakening_numeric_requirements(self):
  import json,tempfile
  from pathlib import Path
  from src.evaluation.browser_planning import prepare
  from src.llm.scripted import ScriptedClient
  from src.orchestration.models import Task
  good={'entry':'index.html','framework':'static','steps':PLAN['steps'][2:]}
  bad={'entry':'index.html','framework':'flask','steps':good['steps']}
  with tempfile.TemporaryDirectory() as folder:
   task=Task('Dashboard',Path(folder),output_files=('index.html',))
   result=prepare(task,ScriptedClient([json.dumps(bad),json.dumps(good)]),{'index.html':'<div id="kpi">1</div>'},directory=Path(folder)/'failures')
   self.assertEqual(result,good)
   evidence=json.loads(next((Path(folder)/'failures').glob('*.json')).read_text())
   self.assertIn('server .py',evidence['error'])
   self.assertIn('flask',evidence['response'])
