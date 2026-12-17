import json,os,tempfile,unittest,urllib.request
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from src.application import deployments as d,runs

SERVER="""from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import os
p=Path(os.environ['AGENTLAB_DATA_DIR'])/'counter.txt'
if not p.exists():p.write_text('0')
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/increment':p.write_text(str(int(p.read_text())+1))
  body=('VERSION:'+p.read_text()).encode();self.send_response(200);self.end_headers();self.wfile.write(body)
HTTPServer(('0.0.0.0',8080),Handler).serve_forever()
"""

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Opt-in Docker upgrade lifecycle integration')
class UpgradeDockerTests(unittest.TestCase):
 evidence={}
 def test_copy_data_activate_restart_and_rollback(self):
  with tempfile.TemporaryDirectory() as folder:
   roots={};records={};created=[]
   self.addCleanup(self.cleanup,created)
   prefix='upgrade-'+uuid4().hex[:12]
   for version in ('v1','v2','broken'):
    key=prefix+'-'+version;root=Path(folder).resolve()/version;root.mkdir();roots[key]=root
    (root/'app.py').write_text(SERVER.replace('VERSION',version) if version!='broken' else 'raise RuntimeError("deliberate candidate failure")',encoding='utf-8')
    meta={'task':{'output_files':['app.py']},'python_image':'python:3.13-slim','deployment':{'framework':'python_http','entry':'app.py','port':8080,'health_path':'/','data_directory':'/data'}}
    if version!='v1':meta['group_origin']={'previous_run_id':prefix+('-v1' if version=='v2' else '-v2')}
    records[key]={'metadata':meta}
   with patch.object(runs,'get_run_workspace',side_effect=lambda key:roots[key]),patch.object(runs,'read_run_checkpoint',side_effect=lambda key:records[key]),patch.object(runs,'get_run_status',return_value={'status':'SUCCEEDED'}):
    first=d.start(prefix+'-v1');created.append(first);self.assertEqual(first['status'],'RUNNING',first)
    self.assertEqual(self.get(first['url']+'increment'),'v1:1')
    second=d.start(prefix+'-v2');created.append(second);self.assertEqual(second['status'],'RUNNING',second)
    self.assertEqual(second['upgrade']['status'],'ACTIVATED',second)
    self.assertEqual(self.get(second['url']),'v2:1')
    self.assertEqual(d.status(prefix+'-v1',force=True)['status'],'STOPPED')
    self.assertEqual(self.get(second['url']+'increment'),'v2:2')
    d.stop(prefix+'-v2');restarted=d.start(prefix+'-v2')
    self.assertEqual(self.get(restarted['url']),'v2:2')
    broken=d.start(prefix+'-broken');created.append(broken)
    self.assertEqual(broken['status'],'FAILED',broken)
    self.assertEqual(broken['upgrade']['status'],'ROLLED_BACK',broken)
    restored=d.status(prefix+'-v2',force=True)
    self.assertEqual(self.get(restored['url']),'v2:2')
    self.evidence.update(first=first,second=second,restarted=restarted,failed_candidate=broken,restored=restored,data_preserved=True)
 def get(self,url):
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
  with opener.open(url,timeout=5) as response:return response.read().decode()
 def cleanup(self,states):
  for state in states:
   try:d._docker('rm','-f',state['container'])
   except (ValueError,OSError):pass
   try:d._docker('volume','rm',state['container']+'-data')
   except (ValueError,OSError):pass
