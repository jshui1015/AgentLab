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

 def test_retry_or_drain_preserves_custom_group_team_on_continuation(self):
  from src.application import runs,group_tasks
  roles={'lead':{'role':'supervisor','title':'Lead'},'dev':{'role':'coder','title':'Dev'},'qa':{'role':'verifier','title':'QA'}}
  parent,failed,retried='1'*32,'2'*32,'3'*32
  with tempfile.TemporaryDirectory() as d:
   db=ConversationStore(Path(d)/'state.sqlite')
   state={'original_goal':'Add dashboard','current_run_id':failed,'current_delivery_id':parent,
          'request_id':'req-1','deliveries':[{'id':'del-1','name':'Booking','versions':[parent],'current_run_id':parent}],
          'confirmed_requirements':[],'delegated_decisions':[],'pending_changes':[]}
   db.save('group:conv1',state,0)
   decision={'kind':'resume','_conversation_key':'group:conv1','_message_id':'m-retry'}
   checkpoints={failed:{'metadata':{'scenario_roles':roles}},parent:{'metadata':{'scenario_roles':roles}}}
   with patch.object(service,'store',return_value=db), \
        patch.object(runs,'read_run_checkpoint',side_effect=lambda rid,**k:checkpoints.get(rid)), \
        patch.object(service,'verified_inputs',return_value=((),None)), \
        patch.object(service,'change_impact',return_value={}), \
        patch.object(service,'_recovered_delivery',return_value='Delivered'), \
        patch.object(group_tasks,'_task_for_goal',return_value=(Path('task.json'),None)) as make_task, \
        patch.object(runs,'start_run',return_value={'run_id':retried,'status':'SUCCEEDED'}) as start_run:
    reply=service._retry_or_drain(decision,failed,{'status':'FAILED'},'en')
   self.assertIn('linked new attempt',reply)
   self.assertEqual(make_task.call_args.args[1],roles)
   self.assertEqual(start_run.call_args.kwargs.get('scenario_roles'),roles)

 def test_retry_or_drain_preserves_custom_group_team_without_parent(self):
  from src.application import runs,group_tasks
  roles={'lead':{'role':'supervisor','title':'Lead'},'dev':{'role':'coder','title':'Dev'},'qa':{'role':'verifier','title':'QA'}}
  group_run,failed,retried='0'*32,'2'*32,'3'*32
  with tempfile.TemporaryDirectory() as d:
   db=ConversationStore(Path(d)/'state.sqlite')
   state={'original_goal':'Build booking app','current_run_id':failed,'current_delivery_id':None,
          'request_id':'req-1','deliveries':[],
          'confirmed_requirements':[],'delegated_decisions':[],'pending_changes':[]}
   db.save('group:conv2',state,0)
   decision={'kind':'resume','_conversation_key':'group:conv2','_message_id':'m-retry-1'}
   checkpoints={failed:{'metadata':{'group_origin':{'source_run_id':group_run}}},
                group_run:{'metadata':{'scenario_roles':roles}}}
   with patch.object(service,'store',return_value=db), \
        patch.object(runs,'read_run_checkpoint',side_effect=lambda rid,**k:checkpoints.get(rid)), \
        patch.object(service,'_recovered_delivery',return_value='Delivered'), \
        patch.object(group_tasks,'_task_for_goal',return_value=(Path('task.json'),None)) as make_task, \
        patch.object(runs,'start_run',return_value={'run_id':retried,'status':'SUCCEEDED'}) as start_run:
    service._retry_or_drain(decision,failed,{'status':'FAILED'},'en')
   self.assertEqual(make_task.call_args.args[1],roles)
   self.assertEqual(start_run.call_args.kwargs.get('scenario_roles'),roles)
