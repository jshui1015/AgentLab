import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.application import delivery_view as view,runs,deployments
from src.storage.conversation_store import ConversationStore

class DeliveryResolutionTests(unittest.TestCase):
 def test_source_and_available_versions_diverge_on_upgrade_failure(self):
  with tempfile.TemporaryDirectory() as folder,patch.object(runs,'PROJECT_ROOT',Path(folder)):
   db=ConversationStore(Path(folder)/'runs/conversation-state.sqlite')
   db.index_delivery({'id':'stable','versions':['v1','v2'],'current_run_id':'v2','name':'Original'})
   states={'v1':{'status':'RUNNING','url':'http://127.0.0.1:1234/','feature_entries':[{'name':'Original','path':'/','purpose':'Home','visible_text':['Original'],'implementation_files':[]}],'entry_verification':{'success':True,'features':[{'path':'/','passed':True,'visible_heading':'Original'}]}},'v2':{'status':'FAILED','error':'candidate failed'}}
   with patch('src.application.conversation_service.store',return_value=db),patch.object(deployments,'status',side_effect=lambda i,**kw:dict(states[i])),patch.object(runs,'read_run_checkpoint',return_value={'metadata':{'task':{'output_files':['index.html']}}}):
    resolved=view.context('v2');self.assertEqual(resolved['source_run_id'],'v2');self.assertEqual(resolved['available_run_id'],'v1')
    self.assertIn('http://127.0.0.1:1234/',view.card('v2'));self.assertIn('not the usable instance',view.card('v2'))
    states['v2']={**states['v1'],'url':'http://127.0.0.1:5678/'}
    resolved=view.context('v1');self.assertEqual(resolved['available_run_id'],'v2');self.assertEqual(resolved['display_name'],'Original')
    self.assertIn('5678',view.card('v1'))
 def test_not_running_or_unverified_instance_is_never_exposed(self):
  with tempfile.TemporaryDirectory() as folder,patch.object(runs,'PROJECT_ROOT',Path(folder)):
   db=ConversationStore(Path(folder)/'runs/conversation-state.sqlite');db.index_delivery({'id':'a','versions':['v'],'current_run_id':'v','name':'App'})
   with patch('src.application.conversation_service.store',return_value=db),patch.object(deployments,'status',return_value={'status':'RUNNING','url':'http://127.0.0.1:1234/','entry_verification':{'success':False}}),patch.object(runs,'read_run_checkpoint',return_value={'metadata':{'task':{'output_files':['index.html']}}}):
    self.assertIsNone(view.context('v')['available_run_id'])

 def test_history_annotation_is_idempotent_and_original_is_immutable(self):
  from unittest.mock import Mock
  from src.ui.gradio_app import _display_history
  text='Original delivery.\n\n<details><summary>Execution details</summary><pre>Run ID: '+'a'*32+'\nTask status: SUCCEEDED</pre></details>'
  history=[{'role':'assistant','content':text}];db=Mock();db.delivery_version.return_value={'current_run_id':'b'*32}
  with patch('src.application.conversation_service.store',return_value=db),patch('src.application.delivery_view.context',return_value={'available_run_id':'b'*32,'kind':'application'}),patch('src.application.delivery_view.card',return_value='CURRENT LINK'):
   once=_display_history(history);twice=_display_history(once)
  self.assertEqual(history[0]['content'],text)
  self.assertEqual(twice[0]['content'].count('CURRENT LINK'),1)
  self.assertEqual(once,twice)

 def test_verified_stopped_predecessor_is_restarted_before_rollback_success(self):
  import json
  from src.application import app_upgrades
  with tempfile.TemporaryDirectory() as folder:
   directory=Path(folder);(directory/'state.json').write_text(json.dumps({'status':'STOPPED','port':8000,'health_path':'/','entry_verification':{'success':True}}))
   def docker(*args):
    if len(args)>2 and '.Config.Labels' in args[2]:return 'parent'
    if len(args)>2 and '.State.Running' in args[2]:return 'false'
    return '127.0.0.1:1234' if args[0]=='port' else ''
   from unittest.mock import Mock
   runner=Mock(side_effect=docker)
   record={'previous_run_id':'parent','previous_container':'old','previous_url':None,'paused':False}
   with patch.object(deployments,'_location',return_value=(directory,directory)),patch.object(app_upgrades,'_check_restored_url') as health:
    result=app_upgrades.finish(record,False,runner)
   self.assertEqual(result['status'],'ROLLED_BACK');runner.assert_any_call('start','old');health.assert_called_once_with('http://127.0.0.1:1234/','/')
   self.assertEqual(json.loads((directory/'state.json').read_text())['status'],'RUNNING')

 def test_app_stop_targets_available_instance_not_failed_source(self):
  from src.application.app_controls import respond
  with patch('src.application.delivery_view.context',return_value={'available_run_id':'usable','available':{'status':'RUNNING'}}),patch.object(deployments,'stop',return_value={'status':'STOPPED'}) as stop:
   respond('Stop the app','failed-source',action='stop')
  stop.assert_called_once_with('usable')
