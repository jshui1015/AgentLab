import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import json,time
from pathlib import Path
from unittest.mock import patch
from src.application import conversation_service as service,runs,human_requests
cases=[('Please continue the approved task.','WAITING_APPROVAL','resume'),('继续刚才已批准的任务','WAITING_APPROVAL','resume'),('Keep going with the paused work.','WAITING_HUMAN','resume'),('先别继续，等我确认。','WAITING_HUMAN','pause'),('How far along is it?','RUNNING','progress'),('Continue the task and make the title shorter.','WAITING_HUMAN','resume')]
report=[]
for text,status,expected in cases:
 t=time.monotonic()
 with patch.object(runs,'get_run_status',return_value={'status':status,'can_resume':True,'checkpoint_phase':'safe'}),patch.object(human_requests,'list_requests',return_value=[]),patch.object(service.deployments,'status',return_value={'status':'STOPPED'}):
  result=service._classify(text,'test-run',active_task={'run_id':'test-run','status':status},history=[{'role':'user','content':'Create an offline workshop agenda webpage.'}])
 report.append({'text':text,'execution_state':status,'expected':expected,'decision':result,'seconds':time.monotonic()-t,'passed':result['kind']==expected})
 print(text,result['kind'],flush=True)
p=Path('docs/evidence/resume-semantic-20261209.json');p.write_text(json.dumps({'scope':'Real DeepSeek semantic routing; runtime states supplied as controlled fixtures. Not full execution acceptance.','cases':report},ensure_ascii=False,indent=2),encoding='utf-8')
