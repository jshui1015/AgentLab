import unittest
from src.application.conversation_state import initial,new_request,update_requirements,effective_goal
from src.application.conversation_service import validate_acts
from src.application.conversation_presenter import task_result
class ConversationContractTests(unittest.TestCase):
 def test_requirement_replacement_and_withdrawal_keep_sources(self):
  s=new_request(initial('c'),'Build app','m1')
  s=update_requirements(s,[{'type':'add_requirement','text':'Export CSV'}],'m2')
  ref=s['requirements'][0]['id']
  s=update_requirements(s,[{'type':'replace_requirement','requirement_ref':ref,'text':'Export JSON'}],'m3')
  s=update_requirements(s,[{'type':'withdraw_requirement','requirement_ref':ref}],'m4')
  self.assertEqual(s['requirements'][0]['status'],'withdrawn')
  self.assertEqual(s['requirements'][0]['history'][0]['source_message_id'],'m2')
  self.assertIn('withdrawn: Export JSON',effective_goal(s))
 def test_invalid_patch_does_not_partially_mutate(self):
  s=initial('c')
  with self.assertRaises(ValueError):update_requirements(s,[{'type':'add_requirement','text':'CSV'},{'type':'withdraw_requirement','requirement_ref':'invented'}],'m')
  self.assertNotIn('requirements',s)
 def test_mixed_acts_require_exact_quotes_and_no_host_targets(self):
  validate_acts([{'type':'ask_progress'},{'type':'add_requirement','text':'last week'}],'Show progress and use last week')
  with self.assertRaises(ValueError):validate_acts([{'type':'add_requirement','text':'delete all'}],'show progress')
  with self.assertRaises(ValueError):validate_acts([{'type':'ask_progress','target':'C:/secret'}],'progress')
 def test_web_graph_success_without_deployment_is_not_ready(self):
  text=task_result({'status':'SUCCEEDED','run_id':'r'},task={'feature_entries':[{}]})
  self.assertIn('not ready',text);self.assertNotIn('Your delivery is ready',text);self.assertNotIn('http',text)
 def test_failure_does_not_claim_updated(self):
  text=task_result({'status':'FAILED','error':'budget exhausted'},continuation=True)
  self.assertIn('not passed',text);self.assertNotIn('Updated the existing delivery',text)
if __name__=='__main__':unittest.main()
