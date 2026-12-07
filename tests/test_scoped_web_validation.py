import os,tempfile,unittest
from pathlib import Path
from src.sandbox.execution_snapshot import ExecutionSnapshot
from src.sandbox.runner import DockerRunner
from src.evaluation.validation_summary import summarize

class SummaryTests(unittest.TestCase):
 def test_graph_success_is_not_external_pass(self):
  self.assertEqual(summarize({},'SUCCEEDED')['artifact_validation'],'UNVERIFIED')
  self.assertEqual(summarize({'qa':{'external_acceptance':{'success':False}}},'SUCCEEDED')['artifact_validation'],'FAILED')
 def test_dangerous_environment_and_extensions_still_require_review(self):
  from types import SimpleNamespace
  from src.sandbox.python_review import review_reasons
  for source in ["import os\nos.environ['PYTHONPATH']='/tmp/evil'", "import sqlite3\nconn=sqlite3.connect(':memory:')\nconn.load_extension('/tmp/evil')"]:
   with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);(root/'test_case.py').write_text(source)
    self.assertTrue(review_reasons(SimpleNamespace(root=root,manifest=[{'path':'test_case.py'}]),guarded_cli=True))
 def test_case_counts(self):
  value=summarize({'qa':{'external_acceptance':{'success':True,'details':{'cases':[{'passed':True}]}}}},'SUCCEEDED')
  self.assertEqual(value['checks'][0]['passed'],1)

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Real offline Docker')
class ScopedWebTests(unittest.TestCase):
 def execute(self,source):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_case.py').write_text(source,encoding='utf-8')
   runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1')
   from src.tools.executor import ExecutionContext
   with_snapshot=ExecutionSnapshot(root,'test_case.py',runner,context=ExecutionContext('r','qa','t',1))
   try:
    self.assertEqual(with_snapshot.review_findings,[],with_snapshot.review_findings)
    self.assertIn('cli_guard_sha256',with_snapshot.binding)
    return with_snapshot.execute(runner)
   finally:with_snapshot.close()
 def test_flask_and_private_sqlite_pass_without_review(self):
  result=self.execute("""import sqlite3, tempfile, os
from flask import Flask
with tempfile.TemporaryDirectory() as folder:
 os.environ['APP_DB']=folder+'/data.db'
 conn=sqlite3.connect(os.environ['APP_DB'])
 conn.execute('create table items (id integer)')
 conn.close()
 app=Flask(__name__)
 @app.get('/')
 def index():return 'ready'
 response=app.test_client().get('/')
 assert response.status_code==200
 assert response.data==b'ready'
""")
  self.assertTrue(result.success,result)
 def test_sqlite_outside_temp_rejected_at_runtime(self):
  result=self.execute("import sqlite3\nsqlite3.connect('/workspace/escape.db')")
  self.assertFalse(result.success);self.assertIn('private /tmp',result.output+result.error)
 def test_sqlite_uri_rejected_at_runtime(self):
  result=self.execute("import sqlite3\nsqlite3.connect('file:/tmp/test.db?mode=rwc',uri=True)")
  self.assertFalse(result.success);self.assertIn('URI',result.output+result.error)

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Real browser Docker')
class BrowserControlsTests(unittest.TestCase):
 def test_actual_date_value_and_chart_update_reject_static_chart(self):
  from src.evaluation.browser_acceptance import check_browser
  html="""<input id="date" type="date"><div id="chart">0</div><script>
 document.querySelector('#date').onchange=()=>document.querySelector('#chart').textContent='3';
 </script>"""
  plan={'steps':[{'action':'capture','selector':'#chart','name':'before'},
   {'action':'fill','selector':'#date','value':'2026-12-05'},
   {'action':'assert_value','selector':'#date','value':'2026-12-05'},
   {'action':'assert_text','selector':'#chart','value':'3'},
   {'action':'assert_changed','selector':'#chart','name':'before'},
   {'action':'assert_path','selector':'body','value':'/'}]}
  good=check_browser({'index.html':html},plan)
  self.assertTrue(good['success'],good)
  bad=check_browser({'index.html':html.replace("textContent='3'","textContent='0'")},plan)
  self.assertFalse(bad['success'],bad)
