import json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from src.application import conversation_service as service,runs,chat
from src.storage.conversation_store import ConversationStore
from src.orchestration.models import AgentProfile
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler

class ConversationUpdateTests(unittest.TestCase):
 def test_pause_at_node_boundary_does_not_execute_or_fake_success(self):
  registry=AgentRegistry();registry.register(AgentProfile('coder','coder',('coding',)))
  handler=Mock(return_value={'success':True})
  plan=json.dumps({'subtasks':[{'id':'a','goal':'Build','capability':'coding','dependencies':[],'acceptance_criteria':['done']}]})
  with patch.object(service,'boundary_pause',return_value=['pause-message']):
   result=GraphScheduler(registry,{'coder':handler}).run(plan,'task')
  handler.assert_not_called();self.assertEqual(result['status'],'WAITING_HUMAN')
  self.assertEqual(result['subtasks'][0]['attempt_count'],0)
 def test_pause_inbox_consumed_once_and_cannot_target_another_run(self):
  with tempfile.TemporaryDirectory() as d,patch.object(runs,'PROJECT_ROOT',Path(d)):
   db=service.store();db.receive('c','m','Pause')
   db.transition('c','m','RECEIVED','INTERPRETED',decision={'kind':'pause','target_run':'allowed'})
   db.transition('c','m','INTERPRETED','QUEUED')
   self.assertEqual(service.boundary_pause('other'),[])
   self.assertEqual(service.boundary_pause('allowed'),['m'])
   self.assertEqual(service.boundary_pause('allowed'),[])
   self.assertEqual(json.loads(db.messages('c')[0]['result'])['status'],'PAUSED_AT_BOUNDARY')
 def test_slow_response_does_not_lock_out_progress_or_erase_other_turn(self):
  from types import SimpleNamespace
  with tempfile.TemporaryDirectory() as d,patch.object(chat,'PROJECT_ROOT',Path(d)),patch.object(chat,'_client',return_value=SimpleNamespace()):
   session=chat.create_chat();entered=threading.Event();release=threading.Event();errors=[]
   def slow(messages):entered.set();release.wait(3);return 'Task finished'
   def worker():
    try:session.respond('Build it',slow,'system')
    except Exception as exc:errors.append(exc)
   t=threading.Thread(target=worker);t.start();self.assertTrue(entered.wait(1))
   other=chat.resume_chat(session.session_id)
   self.assertEqual(other.respond('Progress?',lambda _: 'Running','system'),'Running')
   release.set();t.join(4);self.assertFalse(t.is_alive());self.assertEqual(errors,[])
   contents=[m['content'] for m in session.history()]
   self.assertEqual(contents,['Build it','Task finished','Progress?','Running'])

 def test_failed_change_retains_requirements_for_retry_and_stops_after_success(self):
  with tempfile.TemporaryDirectory() as d,patch.object(runs,'PROJECT_ROOT',Path(d)):
   db=service.store();db.receive('c','m','Add troubleshooting; preserve sections')
   db.transition('c','m','RECEIVED','INTERPRETED',decision={'kind':'change','target_run':'parent'})
   db.transition('c','m','INTERPRETED','QUEUED')
   service.finish_changes(service.queued_changes('parent'),{'status':'FAILED','run_id':'failed'})
   retry=service.queued_changes('parent')
   self.assertEqual(len(retry),1);self.assertIn('preserve sections',service.change_goal(retry))
   service.finish_changes(retry,{'status':'SUCCEEDED','run_id':'updated'})
   self.assertEqual(service.queued_changes('parent'),[])
   self.assertTrue(any(e['kind']=='CHANGE_RETRY_RESULT' for e in db.events('c')))
