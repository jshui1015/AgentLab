import unittest
from src.application.deployments import _bootstrap
class PersistenceTests(unittest.TestCase):
 def test_all_application_adapters_persist_default_temp_storage(self):
  for kind,entry in [('flask','app.py'),('python_http','server.py'),('static','index.html')]:
   code=_bootstrap(kind,entry)
   self.assertLess(code.index("tempfile.tempdir='/data/tmp'"),code.index('runpy') if 'runpy' in code else code.index('import http.server'))
   compile(code,'bootstrap','exec')
