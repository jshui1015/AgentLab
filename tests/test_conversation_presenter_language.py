import re
import unittest
from src.application.conversation_presenter import task_result

class PresenterLanguageTests(unittest.TestCase):
    def body(self, text):return text.split('<details>',1)[0]
    def test_english_request_does_not_expose_chinese_qa_or_internal_node(self):
        raw='index.html 本身满足 R1–R5，但 R6 未满足；缺陷 b15f9ff5858f29f6 AWAITING_RETEST'
        text=task_result({'status':'FAILED','results':{'verifier_final':{'success':False,'feedback':raw}}},task={'goal':'Build a workshop page'})
        self.assertFalse(re.search(r'[\u3400-\u9fff]',self.body(text)))
        self.assertNotIn('verifier_final',self.body(text))
        self.assertIn(raw,text)
        self.assertNotIn('Current blocker',text)
    def test_chinese_request_uses_chinese_user_copy(self):
        text=task_result({'status':'FAILED','error':'Traceback: boom'},task={'original_user_request':'请生成预约页面'})
        self.assertIn('尚未通过验收',self.body(text))
        self.assertNotIn('Traceback',self.body(text))
        self.assertIn('<summary>执行详情</summary>',text)
    def test_explicit_language_overrides_goal(self):
        text=task_result({'status':'FAILED'},task={'goal':'请用 English 输出','language':'en'})
        self.assertFalse(re.search(r'[\u3400-\u9fff]',self.body(text)))
    def test_deployment_stages_have_distinct_messages_and_no_unverified_links(self):
        cases=[({},'Deployment has not completed'),({'status':'STARTING'},'application is starting'),
               ({'status':'FAILED','error':'启动错误'},'could not be started'),
               ({'status':'RUNNING','url':'http://127.0.0.1:1234/'},'has not passed its access checks')]
        for deployment,expected in cases:
            with self.subTest(deployment=deployment):
                text=task_result({'status':'SUCCEEDED','deployment':deployment},task={'feature_entries':[{'path':'/'}]})
                self.assertIn(expected,self.body(text))
                self.assertNotIn('](http',self.body(text))
                self.assertFalse(re.search(r'[\u3400-\u9fff]',self.body(text)))
    def test_nominal_success_without_matching_feature_evidence_is_not_ready(self):
        text=task_result({'status':'SUCCEEDED','deployment':{'status':'RUNNING','entry_verification':{'success':True,'features':[]}}},task={'feature_entries':[{'path':'/dashboard'}]})
        self.assertIn('not ready',self.body(text))
    def test_diagnostics_html_is_escaped(self):
        text=task_result({'status':'FAILED','error':'<script>alert(1)</script>'})
        self.assertNotIn('<script>',text)
        self.assertIn('&lt;script&gt;',text)
    def test_chinese_result_keeps_run_reference_for_ui(self):
        from src.ui.gradio_app import _message_run_id
        run_id='a'*32
        text=task_result({'status':'FAILED','run_id':run_id},task={'goal':'生成网页'})
        self.assertEqual(_message_run_id({'role':'assistant','content':text}),run_id)

    def test_display_history_keeps_details_as_html_without_legacy_reformat(self):
        from src.ui.gradio_app import _display_history
        for goal in ('Build a page','生成网页'):
            text=task_result({'status':'FAILED','run_id':'a'*32,'error':'raw diagnostic'},task={'goal':goal})
            shown=_display_history([{'role':'assistant','content':text}])
            self.assertEqual(shown[0]['content'],text)

    def test_chinese_progress_and_queue_do_not_expose_internal_nodes(self):
        from src.application.conversation_presenter import progress,queued
        text=progress({'status':'RUNNING','subtasks':[{'id':'private_coder_node','status':'RUNNING'}]},'zh')
        self.assertIn('正在进行',self.body(text))
        self.assertNotIn('private_coder_node',self.body(text))
        self.assertIn('private_coder_node',text)
        self.assertIn('已保存',queued('change','zh'))
        self.assertIn('暂停请求',queued('pause','zh'))

    def test_document_navigation_uses_workspace_protocol(self):
        text=task_result({'status':'SUCCEEDED','output_files':['notes/meeting plan.md']})
        from urllib.parse import unquote
        import json
        target=text.split('#artifact-',1)[1].split(')',1)[0]
        self.assertEqual(json.loads(unquote(target)),['','notes/meeting plan.md'])
        self.assertNotIn('file://',text)
