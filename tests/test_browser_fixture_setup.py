import copy,json,os,tempfile,unittest
from pathlib import Path
from src.evaluation.browser_contract import validate
from src.evaluation.browser_acceptance import check_browser

def contract():
 return {'entry':'app.py','framework':'flask','steps':[{'action':'assert_number','selector':'#kpi','value':8},{'action':'capture','selector':'#chart','name':'old'},{'action':'fill','selector':'#date','value':'2030-01-02'},{'action':'click','selector':'#filter'},{'action':'assert_number','selector':'#kpi','value':1},{'action':'assert_changed','selector':'#chart','name':'old'}]}

class SetupContractTests(unittest.TestCase):
 def test_unseeded_nonzero_dynamic_plan_rejected(self):
  for setup in [[],[{'action':'api_request','selector':'body','url':'/records'}],[{'action':'fill','selector':'#date','value':'2030-01-01'},{'action':'click','selector':'#filter'}]]:
   config=contract();config['steps'][0:0]=setup
   with self.assertRaisesRegex(ValueError,'no executable fixture setup'):validate(config,('app.py',),data_required=True)
 def test_post_and_explicit_form_setup_accepted(self):
  for setup in [[{'action':'api_request','selector':'body','url':'/records','method':'POST'},{'action':'reload','selector':'body'}],[{'action':'fill','selector':'#name','value':'Example'},{'action':'submit_fixture','selector':'#create'}]]:
   config=contract();config['steps'][0:0]=setup;validate(config,('app.py',),data_required=True)
 def test_static_embedded_data_not_treated_as_empty_database(self):
  config=contract()|{'entry':'index.html','framework':'static'};validate(config,('index.html',),data_required=True)
 def test_missing_setup_triggers_bounded_planner_repair(self):
  from src.evaluation.browser_planning import prepare
  from src.llm.scripted import ScriptedClient
  from src.orchestration.models import Task
  bad=contract();good=copy.deepcopy(bad);good['steps'][0:0]=[{'action':'api_request','selector':'body','url':'/records','method':'POST'},{'action':'reload','selector':'body'}]
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);task=Task('Dashboard',root,output_files=('app.py',))
   result=prepare(task,ScriptedClient([json.dumps(bad),json.dumps(good)]),{'app.py':'from flask import Flask\napp=Flask(__name__)'},directory=root/'failures')
   self.assertEqual(result,good)
   self.assertIn('fixture setup',json.loads(next((root/'failures').glob('*.json')).read_text())['error'])

@unittest.skipUnless(os.getenv('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Offline Chromium Docker')
class FormSetupBrowserTests(unittest.TestCase):
 def test_successful_form_write_required(self):
  source="from flask import Flask,redirect\napp=Flask(__name__)\n@app.get('/')\ndef index():return '<form method=post action=/create><button id=create>Create</button></form><span id=kpi>1</span>'\n@app.post('/create')\ndef create():return RESPONSE\n"
  plan={'steps':[{'action':'submit_fixture','selector':'#create'},{'action':'assert_number','selector':'#kpi','value':1}]}
  for response,passed in [("redirect('/')",True),("('bad fixture',400)",False)]:
   result=check_browser({'app.py':source.replace('RESPONSE',response)},plan,kind='flask',entry='app.py')
   self.assertEqual(result['success'],passed,result)
   if not passed:self.assertEqual(result.get('failure_kind'),'contract')
