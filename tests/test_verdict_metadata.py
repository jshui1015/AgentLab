import unittest
from types import SimpleNamespace
from src.evaluation.verifier import _finish_metadata
class VerdictMetadataTests(unittest.TestCase):
 def test_file_metadata_does_not_replace_the_verdict_or_coverage(self):
  task=SimpleNamespace(output_files=['report.md'],input_files=[]);events=[]
  args={'passed':False,'feedback':'Failed requirements','files':['report.md'],'requirement_coverage':[{'id':'R1','status':'unverified'}]}
  result=_finish_metadata(args,task,events)
  self.assertFalse(result['passed']);self.assertEqual(result['requirement_coverage'],args['requirement_coverage']);self.assertNotIn('files',result);self.assertEqual(events[0]['files'],['report.md'])
 def test_undeclared_file_metadata_is_rejected(self):
  with self.assertRaises(ValueError):_finish_metadata({'files':['../../secret']},SimpleNamespace(input_files=[],output_files=['report.md']),[])
