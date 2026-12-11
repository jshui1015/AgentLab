import unittest
from src.application.conversation_contract import authorize,delivery,focus
from src.evaluation.conversation_metrics import summarize

class RemediationTests(unittest.TestCase):
 def test_discussion_authorization_blocks_new_and_continue(self):
  for kind in ('new','continue'):
   d=authorize({'kind':kind,'execution_authorization':'deferred'})
   self.assertEqual(d['kind'],'discuss')
 def test_unknown_authorization_rejected(self):
  with self.assertRaises(ValueError):authorize({'kind':'new','execution_authorization':'override_approval'})
 def test_delivery_upgrade_and_replay_keep_identity(self):
  s={'original_goal':'Booking app'};first=delivery(s,'v1');identity=first['id']
  self.assertEqual(delivery(s,'v2','v1')['id'],identity)
  delivery(s,'v2','v1');self.assertEqual(first['versions'],['v1','v2'])
  self.assertEqual(first['current_run_id'],'v2')
  delivery(s,'other');self.assertEqual(len(s['deliveries']),2)
 def test_focus_correction_keeps_requirements(self):
  s={'request_id':'q','requirements':['keep original'],'current_delivery_id':'old'}
  focus(s,authorize({'kind':'continue','target_run':'correct'}),'message')
  self.assertEqual(s['requirements'],['keep original']);self.assertEqual(s['focus']['target_run_id'],'correct')
 def test_unmeasured_metrics_are_not_false_zero_success(self):
  m=summarize([{'understanding':True,'execution':False,'wrong_target':False,'reply_seconds':1.2}])
  self.assertEqual(m['requirement_lost']['sample_size'],0);self.assertIsNone(m['requirement_lost']['rate'])
  self.assertEqual(m['artifact']['sample_size'],0);self.assertEqual(m['execution']['passed'],0)
 def test_stale_running_cannot_replace_terminal_receipt(self):
  from src.ui.gradio_app import _present_run
  text='<details><summary>Execution details</summary><pre>Run ID: '+'a'*32+'\nTask status: SUCCEEDED</pre></details>'
  shown=_present_run([{'role':'assistant','content':text}],'a'*32,'Running')
  self.assertEqual(shown[0]['content'],text)

 def test_version_index_survives_restart_without_promoting_failed_versions(self):
  import tempfile
  from pathlib import Path
  from src.storage.conversation_store import ConversationStore
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'state.sqlite';db=ConversationStore(path);state={'original_goal':'Agenda'}
   db.index_delivery(delivery(state,'v1'));db.index_delivery(delivery(state,'v2','v1'))
   restored=ConversationStore(path)
   self.assertEqual(restored.delivery_version('v1')['current_run_id'],'v2')
   self.assertIsNone(restored.delivery_version('failed'))
