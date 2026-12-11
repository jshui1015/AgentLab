import unittest
from src.evaluation.test_preconditions import analyze
class HelperDefaultTests(unittest.TestCase):
 def test_checked_helper_default_status_is_recognized(self):
  source="""class T:
 def _create(self, expected=201):
  resp=self.client.post('/items')
  self.assertEqual(resp.status_code,expected)
  return resp
 def test_count(self):
  self._create()
"""
  self.assertEqual(analyze(source),[])
 def test_unbound_expected_status_is_not_accepted(self):
  source="""class T:
 def _create(self, expected):
  resp=self.client.post('/items')
  self.assertEqual(resp.status_code,expected)
  return resp
 def test_count(self):
  self._create(whatever)
"""
  self.assertTrue(analyze(source))
