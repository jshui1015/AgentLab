import tempfile,unittest
from pathlib import Path
from src.storage.conversation_store import ConversationStore,VersionConflict
from src.application.conversation_state import initial,new_request,answer_question,effective_goal
class ConversationStateTests(unittest.TestCase):
 def test_clarification_keeps_original_goal_and_exact_source(self):
  s=new_request(initial('c'),'Build shared booking','m1')
  s['pending_question']={'id':'q1','text':'Login needed?'}
  s=answer_question(s,'q1','No login; names only','m2')
  self.assertEqual(s['original_goal'],'Build shared booking')
  self.assertIn('No login; names only',effective_goal(s))
  self.assertEqual(s['confirmed_requirements'][0]['message_id'],'m2')
 def test_version_prevents_lost_update_and_restart_preserves_question(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'conversation.sqlite';db=ConversationStore(p)
   s=initial('c');s['pending_question']={'id':'q','text':'Which app?'}
   first=db.save('c',s,0)
   with self.assertRaises(VersionConflict):db.save('c',s,0)
   self.assertEqual(ConversationStore(p).load('c'),first)
 def test_message_id_is_bound_to_content_and_transitions_persist(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'conversation.sqlite';db=ConversationStore(p)
   db.receive('c','m','Add CSV')
   db.transition('c','m','RECEIVED','INTERPRETED',decision={'kind':'change'})
   db.transition('c','m','INTERPRETED','QUEUED')
   self.assertEqual(ConversationStore(p).receive('c','m','Add CSV')['status'],'QUEUED')
   with self.assertRaises(ValueError):db.receive('c','m','Delete everything')
   with self.assertRaises(VersionConflict):db.transition('c','m','RECEIVED','INTERPRETED')
   self.assertEqual(len(db.events('c')),2)

 def test_concurrent_message_claim_has_one_owner(self):
  from concurrent.futures import ThreadPoolExecutor
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'conversation.sqlite';db=ConversationStore(p);db.receive('c','m','Proceed')
   with ThreadPoolExecutor(max_workers=4) as pool:
    claimed=list(pool.map(lambda _:ConversationStore(p).claim('c','m'),range(4)))
   self.assertEqual(sum(claimed),1)

 def test_double_click_with_different_transport_ids_starts_no_second_message(self):
  from src.storage.conversation_store import DuplicateMessage
  with tempfile.TemporaryDirectory() as d:
   db=ConversationStore(Path(d)/'conversation.sqlite')
   db.receive('c','first','Build the app')
   with self.assertRaises(DuplicateMessage):db.receive('c','second','Build the app')
   self.assertEqual(len(db.messages('c')),1)

 def test_unrelated_new_request_clears_design_but_archives_sources(self):
  s=new_request(initial('c'),'Old document','m1')
  s['proposal']={'text':'Old design'};s['discussion_turns']=[{'text':'No code'}]
  s['explicit_requirements']=[{'text':'Use the old format'}]
  s['confirmed_requirements']=[{'text':'No code','message_id':'m2'}]
  n=new_request(s,'New app','m3')
  self.assertIsNone(n['proposal']);self.assertEqual(n['discussion_turns'],[])
  self.assertEqual(n['explicit_requirements'],[])
  self.assertEqual(n['requests'][0]['confirmed_requirements'][0]['message_id'],'m2')
