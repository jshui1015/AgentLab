import os,socket,tempfile,time,unittest,urllib.request
from urllib.parse import urlsplit
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from src.application import deployments as d,runs

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Docker integration')
class IdleConnectionTests(unittest.TestCase):
 def test_idle_browser_socket_does_not_block_next_request_indefinitely(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder).resolve();key='idle-'+uuid4().hex
   (root/'app.py').write_text("from http.server import HTTPServer,BaseHTTPRequestHandler\nclass Handler(BaseHTTPRequestHandler):\n def do_GET(self):\n  self.send_response(200);self.end_headers();self.wfile.write(b'ready')\nHTTPServer(('127.0.0.1',8000),Handler).serve_forever()\n")
   saved={'metadata':{'task':{'output_files':['app.py']},'python_image':'python:3.13-slim','deployment':{'framework':'python_http','entry':'app.py','port':8000,'health_path':'/','data_directory':'/data'}}}
   with patch.object(runs,'get_run_workspace',return_value=root),patch.object(runs,'read_run_checkpoint',return_value=saved),patch.object(runs,'get_run_status',return_value={'status':'SUCCEEDED'}):
    state=d.start(key)
    try:
     self.assertEqual(state['status'],'RUNNING',state)
     address=urlsplit(state['url'])
     with socket.create_connection((address.hostname,address.port),timeout=3):
      time.sleep(.2);t=time.monotonic()
      opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
      with opener.open(state['url'],timeout=6) as response:self.assertEqual(response.read(),b'ready')
      self.assertLess(time.monotonic()-t,5)
    finally:
     if state.get('container'):
      try:d._docker('rm','-f',state['container'])
      finally:d._docker('volume','rm',state['container']+'-data')
