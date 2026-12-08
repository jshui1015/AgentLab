import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from src.application import app_controls as controls

class ConversationRoutingTests(unittest.TestCase):
    def route(self, text, value, **kwargs):
        client=SimpleNamespace(complete_json=Mock(return_value=json.dumps(value)))
        with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')), patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)), patch.object(controls.deployments,'status',return_value={'status':'STOPPED'}):
            result=controls.route_request(text,'verified-app',**kwargs)
        return result,client

    def decision(self,kind,target='current',answer=False,question=''):
        return dict(kind=kind,action='none',target=target,answers_pending=answer,question=question)

    def test_work_in_different_domains_keeps_original_request_after_controls(self):
        for text in ['Add date filtering and charts to the booking dashboard.', 'Use the previous CSV analysis to compare regional revenue.', 'Make the inventory page easier to use and validate stock quantities.']:
            with self.subTest(text=text):
                result,client=self.route(text,self.decision('continue','D1'),candidates=[('verified-app','Earlier project delivery')],history=[{'role':'user','content':'stop it'}])
                self.assertEqual(result['kind'],'continue')
                self.assertEqual(result['target_run'],'verified-app')
                self.assertEqual(result['request'],text)
                payload=json.loads(client.complete_json.call_args.args[0][1]['content'])
                self.assertEqual(payload['deliveries'][0]['label'],'D1')

    def test_new_work_is_not_blocked_by_ambiguous_control_target(self):
        result,_=self.route('Create an unrelated budget report',self.decision('new','ambiguous'))
        self.assertEqual(result['kind'],'new')

    def test_answer_restores_original_goal_and_all_prior_answers(self):
        original='Extend the app with date filters, room totals and cancellation charts.'
        pending={'request':original,'question':'Which delivery?', 'answers':[{'question':'Which period?','answer':'Last 30 days'}]}
        result,_=self.route('the current app',self.decision('continue','D1',True),pending=pending,candidates=[('verified-app','Booking app')])
        self.assertIn(original,result['request'])
        self.assertIn('Last 30 days',result['request'])
        self.assertIn('the current app',result['request'])
        self.assertEqual(result['target_run'],'verified-app')

    def test_new_task_clarification_cannot_become_continuation_without_delivery(self):
        pending={'request':'Build a team meeting room booking system.',
                 'question':'Is shared SQLite acceptable, and is login needed?', 'answers':[]}
        client=SimpleNamespace(complete_json=Mock(return_value=json.dumps(self.decision('continue','current',True))))
        with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')), patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)):
            result=controls.route_request('Shared SQLite; no login.',None,pending=pending)
        self.assertEqual(result['kind'],'new')
        self.assertTrue(result['answers_pending'])
        self.assertIn(pending['request'],result['request'])
        self.assertIn('Shared SQLite; no login.',result['request'])

    def test_foreign_delivery_and_shell_operation_are_rejected(self):
        for decision in [self.decision('continue','foreign-run'),dict(self.decision('control'),action='shell')]:
            with self.assertRaises(ValueError):self.route('change it',decision)

    def test_group_clarification_persists_and_dispatches_answer_with_parent(self):
        from tests.test_application_messaging import ApplicationMessagingTests
        from src.application import group_tasks
        from src.orchestration.models import Message
        fixture=ApplicationMessagingTests();fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        target='c'*32
        fixture.saved['metadata']['group_launches']={'b'*32:{'origin':{'child_run_id':target,'conversation_id':fixture.group.id},'message':{'content':'Booking application'}}}
        fixture.router.send('supervisor',Message(conversation_id=fixture.group.id,sender_id='supervisor',recipient_ids=('human:user','researcher','coder','verifier'),content='SUCCEEDED · App delivered',kind='task_receipt',task_id=target))
        fixture.saved['negotiation']['router']=fixture.router.snapshot();fixture.store.save(fixture.saved)
        original='Extend the existing project with selected-date charts and cancellation totals.'
        ask={**self.decision('clarify','ambiguous',question='Which earlier delivery?'),'request':original,'target_run':None}
        with patch.object(controls,'route_request',return_value=ask),patch.object(group_tasks,'launch') as launch:
            group_tasks.launch_auto(fixture.run_id,'human:user',fixture.group.id,original,'d'*32)
            launch.assert_not_called()
        saved=fixture.store.load()
        pending=saved['metadata']['pending_conversation_routes'][fixture.group.id]
        self.assertEqual(pending['request'],original)
        answer={**self.decision('continue','D1',True),'target_run':target,'request':original+'\nUser answer: the current app'}
        with patch.object(controls,'route_request',return_value=answer) as route,patch.object(group_tasks,'launch',return_value={'status':'QUEUED'}) as launch:
            group_tasks.launch_auto(fixture.run_id,'human:user',fixture.group.id,'the current app','e'*32)
            self.assertEqual(route.call_args.kwargs['pending']['request'],original)
            self.assertEqual(launch.call_args.kwargs['routing_parent'],'d'*32)
            self.assertEqual(launch.call_args.kwargs['continue_from'],target)
            self.assertEqual(launch.call_args.args[3],'the current app')

if __name__=='__main__':unittest.main()

class InflightRoutingPolicyTests(unittest.TestCase):
    def test_continuation_of_unfinished_work_is_queued(self):
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        decision={'kind':'continue','action':'none','target':'current','answers_pending':False,'question':''}
        client=SimpleNamespace(complete_json=Mock(return_value=json.dumps(decision)))
        with patch('src.config.load_settings',return_value=SimpleNamespace(provider='deepseek')),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)):
            result=controls.route_request('Also add a checklist','run',active_task={'status':'RUNNING','run_id':'run'})
        self.assertEqual(result['kind'],'change')
        self.assertEqual(result['target_run'],'run')
