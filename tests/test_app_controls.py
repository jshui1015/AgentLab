import unittest
from unittest.mock import patch
from src.application import app_controls as c
from src.ui.gradio_app import _display_history

class AppControlTests(unittest.TestCase):
    def test_direct_commands_and_non_command_requests(self):
        for text,expected in [("停止这个应用","stop"),("重启刚才的网站","restart"),("把网站打开给我","open"),
            ("现在运行的是哪个应用","status"),("Please stop this app","stop"),("restart the website","restart"),
            ("open the app","open"),("check the app status","status")]:
            self.assertEqual(c.intent(text),expected,text)
        for text in ("Build an app with a stop button", "停止这个应用然后删除文件", "Explain how to stop this app", "restart some-other-app"):
            self.assertIsNone(c.intent(text),text)

    def test_scoped_action_and_missing_context(self):
        with patch.object(c.deployments,'stop',return_value={"status":"STOPPED"}) as stop:
            self.assertIn("stopped",c.respond("stop this app","current-run"))
            stop.assert_called_once_with("current-run")
            self.assertIn("no application",c.respond("stop this app",None))
            self.assertEqual(stop.call_count,1)

    def test_footer_updates_in_place_and_preserves_task_and_later_messages(self):
        ready={"status":"RUNNING","url":"http://127.0.0.1:9999/"}
        starting=c.append_delivery("Completed","run",{"status":"STARTING"})
        running=c.append_delivery(starting,"run",ready)
        self.assertNotIn("Starting",running)
        self.assertEqual(running.count("Application home"),1)
        self.assertIn("Feature entries",running)
        self.assertNotIn("Open app",running)
        with patch.object(c.deployments,'status',return_value=ready):
            history=_display_history([{"role":"assistant","content":"Completed","_run_id":"run"},
                {"role":"user","content":"Next task"}])
        self.assertIn(ready['url'],history[0]['content'])
        self.assertEqual(history[1]['content'],"Next task")

    def test_feature_links_use_deployed_port_and_require_browser_verification(self):
        state={"status":"RUNNING","url":"http://127.0.0.1:49123/","feature_entries":[
            {"name":"Research insights","path":"/insights/weekly","purpose":"Review weekly findings"}],
            "entry_verification":{"success":True,"features":[{"path":"/insights/weekly","passed":True}]}}
        note=c.delivery_text(state)
        self.assertIn("[Research insights](http://127.0.0.1:49123/insights/weekly)",note)
        self.assertIn("[Application home](http://127.0.0.1:49123/)",note)
        self.assertNotIn(":8080/",note)
        state["entry_verification"]={"success":False,"features":[{"path":"/insights/weekly","passed":False}]}
        note=c.delivery_text(state)
        self.assertIn("no verified links",note)
        self.assertNotIn("http://127.0.0.1:49123/insights/weekly",note)

    def test_plain_chat_persists_control_reply_without_model_or_task_execution(self):
        from tests.test_assistant import AssistantTests
        from src.application import chat,runs
        fixture=AssistantTests();fixture.setUp()
        try:
            record=fixture.session.session.store.load()
            record['latest_run_id']=fixture.run_id
            fixture.session.session.store.save(record)
            with patch.object(c.deployments,'stop',return_value={'status':'STOPPED'}) as stop, patch.object(runs,'start_run') as start:
                answer=fixture.session.reply('stop this app')
                self.assertIn('stopped',answer)
                stop.assert_called_once_with(fixture.run_id)
                start.assert_not_called()
                fixture.client.complete.assert_not_called()
                self.assertEqual(fixture.session.history()[-1]['content'],answer)
        finally:fixture.doCleanups()

    def test_group_control_is_scoped_persisted_and_duplicate_message_not_reexecuted(self):
        from tests.test_application_messaging import ApplicationMessagingTests
        from src.application import group_tasks,messaging
        from src.orchestration.models import Message
        fixture=ApplicationMessagingTests();fixture.setUp()
        try:
            target='c'*32
            fixture.saved['metadata']['group_launches']={'b'*32:{'origin':{
                'child_run_id':target,'conversation_id':fixture.group.id}}}
            fixture.router.send('supervisor',Message(conversation_id=fixture.group.id,
                sender_id='supervisor',recipient_ids=('human:user','researcher','coder','verifier'),
                content='SUCCEEDED · Done',kind='task_receipt',task_id=target))
            fixture.saved['negotiation']['router']=fixture.router.snapshot()
            fixture.store.save(fixture.saved)
            with patch.object(c.deployments,'stop',return_value={'status':'STOPPED'}) as stop:
                for _ in range(2):
                    result=group_tasks.launch_auto(fixture.run_id,'human:user',fixture.group.id,'stop this app','d'*32)
                    self.assertEqual(result['run_id'],target)
                stop.assert_called_once_with(target)
            messages=messaging.list_visible_messages(fixture.run_id,'human:user',fixture.group.id)
            self.assertEqual(len([m for m in messages if m['kind']=='app_control']),2)
            self.assertEqual(fixture.store.load()['nodes'],[])
        finally:fixture.doCleanups()

    def test_short_commands_require_an_associated_delivery_and_no_model_call(self):
        with patch('src.orchestration.runtime.create_agent') as create:
            for text,expected in [('stop','stop'),('STOP!','stop'),('停止','stop'),('restart','restart'),('status','status')]:
                self.assertEqual(c.resolve_intent(text,'verified-run'),expected)
                self.assertIsNone(c.resolve_intent(text,None))
            create.assert_not_called()
        with patch('src.config.load_settings') as settings,patch('src.orchestration.runtime.create_agent') as create:
            settings.return_value.provider='deepseek'
            create.return_value.client.complete_json.return_value='{"action":"none","target":"current"}'
            for text in ('stop and delete files','stop the task','stop other service'):
                self.assertIsNone(c.resolve_intent(text,'verified-run'))
            self.assertEqual(create.call_count,3)

    def test_bare_stop_skips_later_unstarted_task_receipt_and_persists_reply(self):
        from tests.test_application_messaging import ApplicationMessagingTests
        from src.application import group_tasks,messaging
        from src.orchestration.models import Message
        fixture=ApplicationMessagingTests();fixture.setUp()
        try:
            target='c'*32;missing='e'*32
            fixture.saved['metadata']['group_launches']={identity:{'origin':{'child_run_id':child,'conversation_id':fixture.group.id}} for identity,child in [('b'*32,target),('a'*32,missing)]}
            for run,content in [(target,'SUCCEEDED · Run completed'),(missing,'QUEUED · Task request saved.'),(missing,'NEEDS_CLARIFICATION · Please describe your task')]:
                fixture.router.send('supervisor',Message(conversation_id=fixture.group.id,sender_id='supervisor',recipient_ids=('human:user','researcher','coder','verifier'),content=content,kind='task_receipt',task_id=run))
            fixture.saved['negotiation']['router']=fixture.router.snapshot();fixture.store.save(fixture.saved)
            with patch.object(c.deployments,'stop',return_value={'status':'STOPPED'}) as stop,patch.object(group_tasks,'launch') as launch:
                result=group_tasks.launch_auto(fixture.run_id,'human:user',fixture.group.id,'stop','d'*32)
                self.assertEqual(result['status'],'APP_CONTROL');self.assertEqual(result['run_id'],target);self.assertIn('stopped',result['content']);stop.assert_called_once_with(target);launch.assert_not_called()
            messages=messaging.list_visible_messages(fixture.run_id,'human:user',fixture.group.id)
            self.assertTrue(any(m['kind']=='app_control' and 'stopped' in m['content'] for m in messages))
        finally:fixture.doCleanups()
