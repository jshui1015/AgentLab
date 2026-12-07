import json,tempfile,unittest
from types import SimpleNamespace
from pathlib import Path
from src.evaluation.browser_planning import prepare
class BrowserPlanningProtocolTests(unittest.TestCase):
 def config(self):
  return {"entry":"index.html","framework":"static","path":"/","steps":[
    {"action":"assert_number","selector":"#n","value":0},
    {"action":"capture","selector":"#chart","name":"chart"},
    {"action":"fill","selector":"#date","value":"2030-01-01"},
    {"action":"assert_number","selector":"#n","value":0},
    {"action":"assert_changed","selector":"#chart","name":"chart"}]}
 def test_browser_wrapper_normalized_in_its_own_request(self):
  config=self.config();client=SimpleNamespace(complete=lambda messages:json.dumps({"browser_checks":config}))
  task=SimpleNamespace(id="test",goal="dashboard",original_user_request="dashboard",output_files=["index.html"],feature_entries=[])
  with tempfile.TemporaryDirectory() as folder:
   self.assertEqual(prepare(task,client,{"index.html":"<html></html>"},directory=Path(folder)),config)
 def test_action_envelope_repair_is_bounded_and_preserved(self):
  config=self.config();calls=[]
  def complete(messages):
   calls.append(messages)
   return json.dumps({"name":"finish","arguments":{"passed":True}}) if len(calls)==1 else json.dumps(config)
  task=SimpleNamespace(id="test",goal="dashboard",original_user_request="dashboard",output_files=["index.html"],feature_entries=[])
  with tempfile.TemporaryDirectory() as folder:
   self.assertEqual(prepare(task,SimpleNamespace(complete=complete),{"index.html":"<html></html>"},directory=Path(folder)),config)
   self.assertEqual(len(list(Path(folder).glob('*.json'))),1)
  self.assertEqual(len(calls),2)

 def test_transport_hint_wrapper_does_not_change_contract(self):
  config=self.config();client=SimpleNamespace(complete=lambda messages:json.dumps({"type":"json_object","browser_checks":config}))
  task=SimpleNamespace(id="test",goal="dashboard",original_user_request="dashboard",output_files=["index.html"],feature_entries=[])
  with tempfile.TemporaryDirectory() as folder:
   self.assertEqual(prepare(task,client,{"index.html":"<html></html>"},directory=Path(folder)),config)
 def test_browser_prompt_never_requests_finish_envelope(self):
  from src.evaluation.browser_contract import instructions
  self.assertNotIn("corrected finish object",instructions(["app.py"]))
