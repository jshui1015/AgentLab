import unittest
from src.evaluation.verifier import _check_test_source
class StorageBindingTests(unittest.TestCase):
 def test_unbound_explicit_database_cannot_be_used_as_http_defect_evidence(self):
  source="""class Tests:
 def setUp(self):
  self.path = 'temporary/database'
  self.client = app.test_client()
 def test_cancel(self):
  store.create(path=self.path)
  self.client.post('/cancel')
  assert store.get(path=self.path) is None
"""
  with self.assertRaisesRegex(ValueError,'storage binding'):_check_test_source(source)
 def test_bound_temporary_environment_keeps_behavior_checks(self):
  source="""class Tests:
 def setUp(self):
  self.path = 'temporary/database'
  os.environ['APP_DB_PATH'] = self.path
  self.client = app.test_client()
 def test_cancel(self):
  store.create(path=self.path)
  self.client.post('/cancel')
  assert store.get(path=self.path) is None
"""
  _check_test_source(source)
 def test_store_only_fixture_is_not_rejected(self):
  _check_test_source("class Tests:\n def test_store(self):\n  store.get(path=self.path)\n")
