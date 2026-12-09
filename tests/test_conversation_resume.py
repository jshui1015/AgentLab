import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.application import conversation_service as service,runs,human_requests
class ResumeTests(unittest.TestCase):
 def setUp(self):
  self.delivery=patch.object(service,'_recovered_delivery',return_value='Delivery ready');self.delivery.start();self.addCleanup(self.delivery.stop)

 def check(self,status,pending=False,can=True):
  decision={'kind':'resume','request':'Please continue the approved task.','_reply_language':'en'}
  with patch.object(runs,'get_run_status',return_value={'status':status,'can_resume':can}),patch.object(human_requests,'list_requests',return_value=[{'status':'PENDING'}] if pending else []),patch.object(runs,'resume_run',return_value={'status':'SUCCEEDED','run_id':'r'}) as execute:
   result=service.immediate_reply(decision,'r')
   return result,execute.call_count
 def test_running_is_not_restarted(self):self.assertEqual(self.check('RUNNING')[1],0)
 def test_pending_approval_is_not_bypassed(self):self.assertEqual(self.check('WAITING_APPROVAL',True)[1],0)
 def test_approved_checkpoint_resumes(self):self.assertEqual(self.check('WAITING_APPROVAL')[1],1)
 def test_completed_is_not_restarted(self):self.assertEqual(self.check('SUCCEEDED')[1],0)
 def test_unsafe_checkpoint_is_not_replayed(self):self.assertEqual(self.check('WAITING_HUMAN',can=False)[1],0)
 def test_failed_budget_is_not_reset(self):self.assertEqual(self.check('FAILED')[1],0)
 def test_duplicate_resume_message_is_not_replayed_after_completion(self):
  with tempfile.TemporaryDirectory() as d,patch.object(runs,'PROJECT_ROOT',Path(d)),patch.object(runs,'get_run_status',return_value={'status':'WAITING_HUMAN','can_resume':True}),patch.object(human_requests,'list_requests',return_value=[]),patch.object(runs,'resume_run',return_value={'run_id':'r','status':'SUCCEEDED'}) as execute:
   decision={'kind':'resume','request':'Continue','_conversation_key':'c','_message_id':'m'}
   service.immediate_reply(decision,'r')
   service.immediate_reply(decision,'r')
   self.assertEqual(execute.call_count,1)
   self.assertEqual(service.store().execution_result('c:m:resume:r')['status'],'COMPLETED')
 def test_changed_state_after_claim_is_not_replayed(self):
  with tempfile.TemporaryDirectory() as d,patch.object(runs,'PROJECT_ROOT',Path(d)),patch.object(runs,'get_run_status',side_effect=[{'status':'WAITING_HUMAN','can_resume':True},{'status':'RUNNING','can_resume':False}]),patch.object(human_requests,'list_requests',return_value=[]),patch.object(runs,'resume_run') as execute:
   service.immediate_reply({'kind':'resume','request':'Continue','_conversation_key':'c','_message_id':'m'},'r')
   execute.assert_not_called()
 def test_planning_without_checkpoint_replies_without_restarting(self):
  with patch.object(runs,'get_run_status',side_effect=runs.RunPreparing('preparing')),patch.object(runs,'resume_run') as execute:
   reply=service.immediate_reply({'kind':'resume','request':'Continue'},'r')
   self.assertIn('preparing',reply)
   execute.assert_not_called()
 def test_nested_static_entry_detected_without_selecting_ambiguous_pages(self):
  from src.application.deployments import _application_from_contents
  self.assertEqual(_application_from_contents({'updated/index.html':'<!DOCTYPE html><h1>Demo</h1>'}),('static','updated/index.html'))
  self.assertEqual(_application_from_contents({'a/index.html':'<html>','b/index.html':'<html>'}),(None,None))
 def test_execution_claim_survives_store_reopen(self):
  from src.storage.conversation_store import ConversationStore
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'state.sqlite';first=ConversationStore(path)
   self.assertTrue(first.claim_execution('same-message'))
   second=ConversationStore(path)
   self.assertFalse(second.claim_execution('same-message'))
   second.complete_execution('same-message',{'run_id':'r','status':'SUCCEEDED'})
   self.assertEqual(ConversationStore(path).execution_result('same-message')['status'],'COMPLETED')
 def test_approval_callback_wins_race_without_second_resume(self):
  with tempfile.TemporaryDirectory() as d,patch.object(runs,'PROJECT_ROOT',Path(d)),patch.object(runs,'get_run_status',side_effect=[{'status':'WAITING_APPROVAL','can_resume':True},{'status':'SUCCEEDED','can_resume':True}]),patch.object(human_requests,'list_requests',return_value=[]),patch.object(runs,'resume_run') as execute:
   service.immediate_reply({'kind':'resume','request':'Continue','_conversation_key':'c','_message_id':'m'},'r')
   execute.assert_not_called()
 def test_finished_task_drains_saved_changes_through_verified_parent(self):
  from src.application.conversation_state import initial
  with tempfile.TemporaryDirectory() as d,patch.object(runs,'PROJECT_ROOT',Path(d)):
   db=service.store();state=initial('c');state.update(current_run_id='parent',current_delivery_id='parent',original_goal='Original goal',deliveries=[{'id':'d','name':'Demo','current_run_id':'parent','versions':['parent']}]);db.save('c',state,0)
   db.receive('c','change','Add footer');db.transition('c','change','RECEIVED','INTERPRETED',decision={'kind':'change','target_run':'parent'});db.transition('c','change','INTERPRETED','QUEUED')
   with patch.object(service,'execute_continuation',return_value={'run_id':'next','status':'WAITING_HUMAN'}) as execute:
    service._retry_or_drain({'_conversation_key':'c','_message_id':'resume'},'parent',{'status':'SUCCEEDED'},'en')
    self.assertEqual(execute.call_args.args[1],'parent');self.assertIn('Add footer',execute.call_args.args[0])
    self.assertEqual(service.queued_changes('parent'),[])
if __name__=='__main__':unittest.main()
