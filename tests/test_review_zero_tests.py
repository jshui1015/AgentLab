import tempfile,unittest,os
from pathlib import Path
from types import SimpleNamespace
from src.evaluation.test_preconditions import inspect
from src.tools.files import FileTools
from src.sandbox.python_review import review_reasons

class ZeroTests(unittest.TestCase):
 def test_pytest_module_cannot_be_replayed_as_unittest(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_functions.py').write_text('def test_x(): assert True')
   (root/'test_entry.py').write_text('import unittest\nimport test_functions as delivered\nsuite=unittest.TestLoader().loadTestsFromModule(delivered)')
   issues=inspect(FileTools(root),'test_entry.py')
   self.assertIn('pytest_functions_require_pytest_runner',[i['rule'] for i in issues])
   self.assertIn('test_functions_have_no_runner',[i['rule'] for i in inspect(FileTools(root),'test_functions.py')])
 def test_reload_of_standard_library_requires_review(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_case.py').write_text('import importlib,os\nimportlib.reload(os)')
   self.assertTrue(review_reasons(SimpleNamespace(root=root,manifest=[{'path':'test_case.py'}]),guarded_cli=True))

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Real Docker')
class GuardRuntime(unittest.TestCase):
 def test_empty_unittest_fails(self):
  from src.sandbox.runner import DockerRunner
  from src.sandbox.execution_snapshot import ExecutionSnapshot
  from src.tools.executor import ExecutionContext
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'test_empty.py').write_text('import unittest\nunittest.TextTestRunner().run(unittest.TestSuite())')
   runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1')
   snap=ExecutionSnapshot(root,'test_empty.py',runner,context=ExecutionContext('r','qa','test',1))
   try:result=snap.execute(runner)
   finally:snap.close()
   self.assertFalse(result.success);self.assertIn('ZERO_TESTS_COLLECTED',result.error+result.output)
