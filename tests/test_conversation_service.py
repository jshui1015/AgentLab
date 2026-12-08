import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.storage.conversation_store import ConversationStore
from src.application import conversation_service as service

def decision(kind='new',**kw):
 return {**dict(kind=kind,action='none',target='current',target_run=None,answers_pending=False,question='',request='Build a shared app'),**kw}
class ConversationServiceTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.db=ConversationStore(Path(self.temp.name)/'state.sqlite')
  self.patch=patch.object(service,'store',return_value=self.db);self.patch.start()
 def tearDown(self):self.patch.stop();self.temp.cleanup()
 def route(self,text,message,d):
  with patch.object(service,'_classify',return_value=d):return service.route_request(text,None,conversation_key='c',message_id=message)
 def test_clarify_short_answer_keeps_original_request_after_restart(self):
  self.route('Build a shared app','m1',decision('clarify',question='Login needed?'))
  service.record_result('c','m1',{'clarification':'Login needed?'})
  d=decision();d['answers_pending']=True
  r=self.route('No login; names only','m2',d)
  self.assertIn('Build a shared app',r['request']);self.assertIn('No login; names only',r['request'])
 def test_control_does_not_overwrite_goal(self):
  self.route('Build a shared app','m1',decision())
  self.route('Stop the app','m2',decision('control'))
  self.assertEqual(self.db.load('c')['original_goal'],'Build a shared app')
 def test_duplicate_message_does_not_reclassify(self):
  self.route('Build a shared app','m1',decision())
  with patch.object(service,'_classify') as classify:
   service.route_request('Build a shared app',None,conversation_key='c',message_id='m1')
   classify.assert_not_called()
 def test_model_error_preserves_goal_without_action(self):
  self.route('Build a shared app','m1',decision())
  with patch.object(service,'_classify',side_effect=ValueError('bad protocol')):
   with self.assertRaises(ValueError):service.route_request('Change it',None,conversation_key='c',message_id='m2')
  self.assertEqual(self.db.load('c')['original_goal'],'Build a shared app')

 def test_terminal_update_starts_continuation_instead_of_orphan_queue(self):
  self.route('Build a shared app','m1',decision())
  with patch.object(service,'_classify',return_value=decision('change',request='Add a checklist')),patch('src.application.runs.get_run_status',return_value={'status':'SUCCEEDED'}):
   r=service.route_request('Add a checklist','owned',conversation_key='c',message_id='m2')
  self.assertEqual(r['kind'],'continue');self.assertEqual(r['target_run'],'owned')
  self.assertEqual(self.db.messages('c')[-1]['status'],'INTERPRETED')
  self.assertEqual(self.db.queued_for_run('owned'),[])
 def test_completion_during_classification_rechecks_status(self):
  self.route('Build a shared app','m1',decision())
  with patch.object(service,'_classify',return_value=decision('change')),patch('src.application.runs.get_run_status',side_effect=[{'status':'RUNNING'},{'status':'SUCCEEDED'}]):
   r=service.route_request('Add a checklist','owned',active_task={'run_id':'owned'},conversation_key='c',message_id='m2')
  self.assertEqual(r['kind'],'continue');self.assertEqual(r['target_run'],'owned')
 def test_failed_execution_preserves_change_without_starting_against_failed_snapshot(self):
  self.route('Build a shared app','m1',decision())
  with patch.object(service,'_classify',return_value=decision('change')),patch('src.application.runs.get_run_status',return_value={'status':'FAILED'}):
   r=service.route_request('Add a checklist','failed',conversation_key='c',message_id='m2')
  self.assertEqual(r['kind'],'change');self.assertEqual(len(self.db.queued_for_run('failed')),1)

 def test_mixed_progress_and_change_is_durable_and_answers_both(self):
  self.route('Build a shared app','m1',decision())
  d=decision('change',acts=[{'type':'ask_progress'},{'type':'add_requirement','text':'Add CSV'}])
  with patch.object(service,'_classify',return_value=d),patch('src.application.runs.get_run_status',return_value={'status':'RUNNING','subtasks':[]}):
   r=service.route_request('Progress? Add CSV','owned',active_task={'run_id':'owned'},conversation_key='c',message_id='m2')
   answer=service.immediate_reply(r,'owned')
  saved=self.db.load('c')
  self.assertEqual(saved['original_goal'],'Build a shared app')
  self.assertEqual(saved['requirements'][0]['text'],'Add CSV')
  self.assertEqual(saved['requirements'][0]['source_message_id'],'m2')
  self.assertEqual(len(self.db.queued_for_run('owned')),1)
  self.assertIn('RUNNING',answer);self.assertIn('saved',answer)
 def test_failed_run_change_survives_restart_into_retry_goal(self):
  from src.application.conversation_state import effective_goal
  self.route('Build a shared app','m1',decision())
  with patch.object(service,'_classify',return_value=decision('change')),patch('src.application.runs.get_run_status',return_value={'status':'FAILED'}):
   service.route_request('Add CSV','failed',conversation_key='c',message_id='m2')
  restored=ConversationStore(self.db.path).load('c') if hasattr(self.db,'path') else self.db.load('c')
  self.assertIn('Add CSV',effective_goal(restored))
  self.assertIn('Build a shared app',effective_goal(restored))
