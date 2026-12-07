import os,subprocess,sys,tempfile,unittest
from pathlib import Path
RUNNER=Path(__file__).resolve().parents[1]/'src/sandbox/test_runner.py'
SOURCE="""import sys,unittest
READY=False
def setUpModule():
 global READY
 assert sys.modules[__name__].__dict__ is globals()
 READY=True
 unittest.addModuleCleanup(lambda: print('MODULE_CLEANUP'))
 print('MODULE_SETUP')
def tearDownModule():
 print('MODULE_TEARDOWN')
class Checks(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  assert READY
  cls.addClassCleanup(lambda: print('CLASS_CLEANUP'))
  print('CLASS_SETUP')
 @classmethod
 def tearDownClass(cls):print('CLASS_TEARDOWN')
 def test_ready(self):self.assertTrue(READY)
"""
class FixtureLifecycleTests(unittest.TestCase):
 def execute(self,source,mode):
  with tempfile.TemporaryDirectory() as folder:
   entry=Path(folder)/'test_fixture.py';entry.write_text(source,encoding='utf-8')
   return subprocess.run([sys.executable,str(RUNNER),mode,str(entry)],capture_output=True,text=True,timeout=30)
 def test_fixture_identity_setup_teardown_and_cleanup(self):
  for mode,main in [('suite',False),('test',False),('test',True)]:
   with self.subTest(mode=mode,main=main):
    result=self.execute(SOURCE+('\nif __name__=="__main__":unittest.main()' if main else ''),mode)
    self.assertEqual(result.returncode,0,result.stderr)
    for token in ['MODULE_SETUP','MODULE_TEARDOWN','MODULE_CLEANUP','CLASS_SETUP','CLASS_TEARDOWN','CLASS_CLEANUP']:self.assertEqual(result.stdout.count(token),1,result.stdout)
 def test_fixture_failure_is_not_a_pass_and_cleanup_runs(self):
  source=SOURCE.replace(" print('MODULE_SETUP')"," raise RuntimeError('fixture failed')")
  result=self.execute(source,'suite')
  self.assertNotEqual(result.returncode,0)
  self.assertIn('fixture failed',result.stderr);self.assertIn('MODULE_CLEANUP',result.stdout)
 def test_real_assertion_failure_remains_failure(self):
  result=self.execute(SOURCE.replace('self.assertTrue(READY)','self.assertFalse(READY)'),'suite')
  self.assertNotEqual(result.returncode,0);self.assertIn('FAILED',result.stderr)
 def test_empty_suite_rejected(self):
  result=self.execute('import unittest','suite')
  self.assertNotEqual(result.returncode,0);self.assertIn('ZERO_TESTS_COLLECTED',result.stderr)
