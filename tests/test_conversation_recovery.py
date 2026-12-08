import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from src.application import conversation_service as service
from src.storage.conversation_store import ConversationStore
class ConversationRecoveryTests(unittest.TestCase):
 def test_completed_turn_replays_decision_without_calling_model(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'state.sqlite';db=ConversationStore(p)
   decision={'kind':'discuss','action':'none','target':'current','target_run':None,'answers_pending':False,'question':'','request':'Plan it'}
   with patch.object(service,'store',return_value=db),patch.object(service,'_classify',return_value=decision):
    service.route_request('Plan it',None,conversation_key='c',message_id='m')
    service.record_result('c','m',{'proposal':'Saved proposal'})
   with patch.object(service,'store',return_value=ConversationStore(p)),patch.object(service,'_classify') as model:
    result=service.route_request('Plan it',None,conversation_key='c',message_id='m')
    self.assertEqual(result['kind'],'discuss');model.assert_not_called()
   self.assertEqual(ConversationStore(p).load('c')['proposal']['text'],'Saved proposal')
 def test_no_resume_can_bypass_an_existing_approval(self):
  from src.application import runs,human_requests
  decision={'kind':'resume'}
  with patch.object(runs,'get_run_status',return_value={'status':'WAITING_HUMAN','can_resume':True}),patch.object(human_requests,'list_requests',return_value=[{'status':'PENDING'}]),patch.object(runs,'resume_run') as resume:
   text=service.immediate_reply(decision,'run')
   self.assertIn('approval',text);resume.assert_not_called()
 def test_unowned_delivery_is_rejected_before_reading_any_file(self):
  from src.application import runs
  with patch.object(runs,'read_run_checkpoint') as read:
   with self.assertRaisesRegex(ValueError,'belong'):service.verified_inputs('someone-elses-run',{'my-run'})
   read.assert_not_called()

 def test_pause_wait_is_persisted_and_counted_once_after_resume(self):
  from src.orchestration.run_events import RunClock
  with patch('src.orchestration.run_events.utc_now',return_value='2026-12-08T00:00:00+00:00'):
   clock=RunClock('task');clock.paused(['m1','m2']);saved=clock.snapshot()
  with patch('src.orchestration.run_events.utc_now',return_value='2026-12-08T00:00:10+00:00'):
   restored=RunClock('task',saved);snapshot=restored.snapshot()
  self.assertEqual(snapshot['timing']['human_wait_elapsed_seconds'],10)
  self.assertEqual(sum(e['event_type']=='conversation.resumed' for e in snapshot['run_events']),2)
