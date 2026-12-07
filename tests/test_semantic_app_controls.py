import json,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from src.application import app_controls as controls

class SemanticAppControlsTests(unittest.TestCase):
 def classify(self,text,decision,**kwargs):
  client=SimpleNamespace(complete_json=Mock(return_value=json.dumps(decision)),complete=Mock())
  with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)),patch.object(controls.deployments,'status',return_value={'status':'RUNNING','kind':'flask'}) as state:
   result=controls.resolve_intent(text,'current-delivery',**kwargs)
   state.assert_called_once_with('current-delivery',inspect_container=False)
  self.assertIn('json',client.complete_json.call_args.args[0][0]['content'].lower())
  return result,json.loads(client.complete_json.call_args.args[0][1]['content'])
 def test_pronouns_and_expressions_without_old_keywords_reach_semantic_classifier(self):
  history=[{'role':'assistant','content':'Your booking page is ready.'}]
  for text,action in [('先别让它跑着了','stop'),('Could you bring it back for me?','start'),('我想再看一眼刚才那个','open')]:
   result,payload=self.classify(text,{'action':action,'target':'current'},history=history)
   self.assertEqual(result,action);self.assertEqual(payload['request'],text);self.assertEqual(payload['recent_messages'][0]['content'],history[0]['content']);self.assertEqual(payload['application']['status'],'RUNNING')
 def test_questions_and_feature_requests_are_not_lifecycle_operations(self):
  for text in ['为什么它会拒绝重复预约？','Add a weekly CSV export','What if I closed it?','He said "turn it off"; translate that sentence.']:
   result,_=self.classify(text,{'action':'none','target':'current'});self.assertIsNone(result)
 def test_active_task_and_app_are_distinct_targets(self):
  result,payload=self.classify('先暂停一下',{'action':'stop','target':'ambiguous'},active_task={'status':'RUNNING'});self.assertEqual(result,'clarify');self.assertEqual(payload['active_task']['status'],'RUNNING')
  result,_=self.classify('不要继续算了，我要换需求',{'action':'stop','target':'task'},active_task={'status':'RUNNING'});self.assertEqual(result,'task_control')
  self.assertEqual(controls.resolve_intent('stop','run',active_task={'status':'RUNNING'}),'clarify')
 def test_task_preparation_is_active_context(self):
  from src.application import runs
  with patch.object(runs,'get_run_status',side_effect=runs.RunPreparing('planning')):
   self.assertEqual(controls.task_context('run'),{'status':'PREPARING'})
 def test_none_with_ambiguous_target_is_clarification_not_a_new_task(self):
  result,_=self.classify('关掉别的电脑上那个',{'action':'none','target':'ambiguous'});self.assertEqual(result,'clarify')
 def test_ambiguous_and_task_requests_do_not_stop_the_app(self):
  with patch.object(controls.deployments,'stop') as stop:
   self.assertIn('current app',controls.respond('pause that','run',action='clarify'))
   self.assertIn('not supported',controls.respond('stop the task','run',action='task_control'))
   stop.assert_not_called()
 def test_arbitrary_command_id_duplicate_key_and_wrong_types_rejected(self):
  for raw in ['{"action":"shell","target":"current"}','{"action":"stop","target":"foreign-run"}','{"action":"stop","target":"current","run_id":"foreign"}','{"action":"none","action":"stop","target":"current"}','{"action":[],"target":"current"}']:
   client=SimpleNamespace(complete_json=Mock(return_value=raw),complete=Mock())
   with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)),patch.object(controls.deployments,'status',return_value={'status':'RUNNING'}),patch.object(controls.deployments,'stop') as stop:
    with self.assertRaises(ValueError):controls.resolve_intent('先把它收起来','run')
    self.assertIn('retry',controls.respond('please put it away','run'));stop.assert_not_called()
 def test_illegal_enum_has_one_bounded_schema_repair(self):
  client=SimpleNamespace(complete_json=Mock(side_effect=['{"action":"ambiguous","target":"ambiguous"}','{"action":"none","target":"ambiguous"}']),complete=Mock())
  with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)),patch.object(controls.deployments,'status',return_value={'status':'RUNNING'}):
   self.assertEqual(controls.resolve_intent('先暂停一下','run',active_task={'status':'RUNNING'}),'clarify');self.assertEqual(client.complete_json.call_count,2)
 def test_classifier_failure_returns_feedback_without_execution(self):
  with patch.object(controls,'resolve_intent',side_effect=ValueError('bad reply')),patch.object(controls.deployments,'stop') as stop:
   self.assertIn('retry',controls.respond('put it away','run'));stop.assert_not_called()
 def test_long_natural_message_is_not_blocked_at_old_500_character_limit(self):
  text='We are done for now. '*35+'Please put it away for the evening.'
  result,payload=self.classify(text,{'action':'stop','target':'current'});self.assertEqual(result,'stop');self.assertEqual(payload['request'],text)
 def test_plain_chat_persists_semantic_control_without_starting_task(self):
  from tests.test_assistant import AssistantTests
  from src.application import runs
  fixture=AssistantTests();fixture.setUp()
  try:
   record=fixture.session.session.store.load();record['latest_run_id']=fixture.run_id;fixture.session.session.store.save(record)
   client=SimpleNamespace(complete_json=Mock(return_value='{"action":"stop","target":"current"}'),complete=Mock())
   with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)),patch.object(controls.deployments,'status',return_value={'status':'RUNNING'}),patch.object(controls.deployments,'stop',return_value={'status':'STOPPED'}) as stop,patch.object(runs,'start_run') as start:
    reply=fixture.session.reply('先别让它跑着了');self.assertIn('停止',reply);stop.assert_called_once_with(fixture.run_id);start.assert_not_called();fixture.client.complete.assert_not_called();self.assertEqual(fixture.session.history()[-1]['content'],reply)
  finally:fixture.doCleanups()
 def test_group_duplicate_reuses_reply_without_reclassifying_or_reexecuting(self):
  from tests.test_application_messaging import ApplicationMessagingTests
  from src.application import group_tasks
  from src.orchestration.models import Message
  fixture=ApplicationMessagingTests();fixture.setUp()
  try:
   target='c'*32;fixture.saved['metadata']['group_launches']={'b'*32:{'origin':{'child_run_id':target,'conversation_id':fixture.group.id}}}
   fixture.router.send('supervisor',Message(conversation_id=fixture.group.id,sender_id='supervisor',recipient_ids=('human:user','researcher','coder','verifier'),content='SUCCEEDED · App delivered',kind='task_receipt',task_id=target));fixture.saved['negotiation']['router']=fixture.router.snapshot();fixture.store.save(fixture.saved)
   client=SimpleNamespace(complete_json=Mock(return_value='{"action":"stop","target":"current"}'),complete=Mock())
   with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)),patch.object(controls.deployments,'status',return_value={'status':'RUNNING'}),patch.object(controls.deployments,'stop',return_value={'status':'STOPPED'}) as stop,patch.object(group_tasks,'launch') as launch:
    one=group_tasks.launch_auto(fixture.run_id,'human:user',fixture.group.id,'先别让它跑着了','d'*32);two=group_tasks.launch_auto(fixture.run_id,'human:user',fixture.group.id,'先别让它跑着了','d'*32);self.assertEqual(one,two);self.assertEqual(one['status'],'APP_CONTROL');client.complete_json.assert_called_once();stop.assert_called_once_with(target);launch.assert_not_called()
  finally:fixture.doCleanups()
