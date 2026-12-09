import json,unittest
from unittest.mock import Mock,patch
from src.application.conversation_facts import Fact,render,result_facts
from src.application.conversation_presenter import task_result

class GroundedDeliveryTests(unittest.TestCase):
 def test_model_cannot_add_claim_or_remove_fact(self):
  facts=[Fact('a','File generated.','文件已生成。','outputs')]
  for output in ('{"order":["deployed"]}','{"order":[],"text":"Deployed!"}','broken'):
   model=Mock();model.complete_json.return_value=output
   self.assertEqual(render(facts,organizer=model),'File generated.')
 def test_model_failure_does_not_fail_delivery(self):
  model=Mock();model.complete_json.side_effect=RuntimeError('quota')
  self.assertEqual(render([Fact('a','Saved.','已保存。','outputs')],organizer=model),'Saved.')
 def test_output_language_does_not_change_chat_language(self):
  text=task_result({'status':'SUCCEEDED','output_files':['report.md']},task={'original_user_request':'请生成英文报告','output_language':'en'})
  self.assertIn('成果已可使用',text)
 def test_no_invented_preservation_or_browser_success(self):
  facts=result_facts({'status':'SUCCEEDED'},{},['index.html'])
  text=render(facts)
  self.assertNotIn('unchanged',text);self.assertNotIn('browser',text)
 def test_testing_error_is_not_reported_as_implementation_defect(self):
  text=render(result_facts({'status':'FAILED','results':{'qa':{'success':False,'failure_kind':'testing_error'}}},{},[]))
  self.assertIn('tests need correction',text);self.assertIn('does not establish',text)
 def test_raw_deployment_error_is_only_in_diagnostics(self):
  text=task_result({'status':'FAILED','deployment':{'status':'FAILED','error':'原始容器报错'}},task={'goal':'Build web app'})
  self.assertNotIn('原始容器报错',text.split('<details>',1)[0]);self.assertIn('<summary>Diagnostics</summary>',text)
 def test_failed_upgrade_keeps_previous_available_link(self):
  state={'status':'RUNNING','url':'http://127.0.0.1:1234/','feature_entries':[],'entry_verification':{'success':True}}
  with patch('src.application.delivery_view.context',return_value={'available':state}):
   text=task_result({'status':'FAILED','run_id':'a'*32},task={'goal':'Update app'})
  self.assertIn('previous usable version',text);self.assertIn('http://127.0.0.1:1234/',text)

 def test_preservation_requires_matching_verified_snapshot(self):
  current={'metadata':{'conversation_parent':'old'},'results':{'qa':{'success':True,'verified_artifacts':{'keep.md':'same','edit.md':'new'}}}}
  previous={'results':{'qa':{'success':True,'verified_artifacts':{'keep.md':'same','edit.md':'old'}}}}
  with patch('src.application.runs.read_run_checkpoint',side_effect=[current,previous]):
   facts=result_facts({'status':'SUCCEEDED','run_id':'new'},{},[])
  self.assertEqual(next(f.en for f in facts if f.id=='unchanged'),'Verified unchanged files: keep.md.')
  self.assertEqual(next(f.en for f in facts if f.id=='modified'),'Updated files: edit.md.')
