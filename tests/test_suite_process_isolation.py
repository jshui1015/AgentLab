import os,tempfile,unittest
from pathlib import Path
from src.sandbox.runner import DockerRunner
from src.sandbox.execution_snapshot import ExecutionSnapshot
from src.tools.executor import ExecutionContext
from src.sandbox.python_review import review_reasons
from types import SimpleNamespace

class FindingsTests(unittest.TestCase):
 def test_alias_cannot_replace_guarded_search_path(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_case.py').write_text("import sys as s\ns.path=['/etc']")
   findings=review_reasons(SimpleNamespace(root=root,manifest=[{'path':'test_case.py'}]),guarded_cli=True)
   self.assertTrue(any('Replacing' in item for item in findings),findings)
 def test_pytest_entry_is_assigned_to_trusted_runner(self):
  from src.evaluation.test_preconditions import inspect
  from src.tools.files import FileTools
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_case.py').write_text('import pytest\ndef test_ok(): assert True')
   self.assertEqual(inspect(FileTools(root),'test_case.py'),[])
 def test_dialog_requires_explicit_plan_action(self):
  from src.evaluation.browser_acceptance import validate_plan
  validate_plan({'steps':[{'action':'accept_dialog','selector':'body'}]})
 def test_actual_guarded_reason_is_shown(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_case.py').write_text('import os\nimport threading\nthreading.Timer(1,print)')
   snap=ExecutionSnapshot(root,'test_case.py',DockerRunner(),context=ExecutionContext('r','qa','t',1))
   try:self.assertTrue(any('Timer' in x for x in snap.review_findings),snap.review_findings)
   finally:snap.close()

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Real offline Docker')
class IsolatedSuiteTests(unittest.TestCase):
 def check(self,bad=False,dynamic=False):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   (root/'app.py').write_text("import os\nVALUE=os.environ.get('APP_DB')")
   (root/'test_delivered.py').write_text("import os,unittest\nos.environ['APP_DB']='/tmp/delivered.db'\nimport app\nclass Tests(unittest.TestCase):\n def test_value(self): self.assertEqual(app.VALUE,"+repr('/tmp/wrong.db' if bad else '/tmp/delivered.db')+")\n")
   (root/'test_qa.py').write_text("import os,unittest\nos.environ['APP_DB']='/tmp/qa.db'\nimport app\nimport test_delivered\nassert os.environ['APP_DB']=='/tmp/qa.db', 'test import leaked environment'\nclass QA(unittest.TestCase):\n def test_qa(self): self.assertEqual(app.VALUE,'/tmp/qa.db')\nsuite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(QA),unittest.defaultTestLoader.loadTestsFromModule(test_delivered)])\nresult=unittest.TextTestRunner().run(suite)\nassert result.wasSuccessful()")
   if dynamic:
    qa=root/'test_qa.py'
    qa.write_text(qa.read_text().replace('import test_delivered',
      "import importlib.util\nspec=importlib.util.spec_from_file_location('test_delivered','/workspace/test_delivered.py')\ntest_delivered=importlib.util.module_from_spec(spec)\nspec.loader.exec_module(test_delivered)"))
   runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1');snap=ExecutionSnapshot(root,'test_qa.py',runner,context=ExecutionContext('r','qa','t',1))
   try:
    if dynamic:self.assertTrue(all("importlib.util" in finding for finding in snap.review_findings))
    else:self.assertEqual(snap.review_findings,[])
    result=snap.execute(runner)
   finally:snap.close()
   self.assertEqual(result.success,not bad,result)
   self.assertIn('ISOLATED_DELIVERED_SUITE',result.output)
   if bad:self.assertIn('AssertionError',result.output+result.error)
 def test_import_path_cannot_escape_snapshot(self):
  for path,expected in [('/workspace/tests',True),('/etc',False)]:
   with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);(root/'test_path.py').write_text('import sys\nsys.path.insert(0,'+repr(path)+')')
    runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1');snap=ExecutionSnapshot(root,'test_path.py',runner,context=ExecutionContext('r','qa','t',1))
    try:result=snap.execute(runner)
    finally:snap.close()
    self.assertEqual(result.success,expected,result)
 def test_qa_and_delivered_module_caches_are_isolated(self):self.check()
 def test_genuine_delivered_failure_is_not_masked(self):self.check(True)

 def test_dynamic_suite_import_does_not_pollute_qa(self):self.check(dynamic=True)
 def test_dynamic_suite_real_failure_still_fails(self):self.check(True,dynamic=True)
