"""Live DeepSeek test-fixture correction; business source is read-only."""
import hashlib,json,sys,time
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.runs import PROJECT_ROOT
from src.config import load_settings
from src.orchestration.runtime import create_agent
from src.orchestration.models import Task
from src.hitl.service import ExecutionContext,HumanApprovalService
from src.hitl.store import ApprovalStore
from src.tools.executor import ToolExecutor
from src.sandbox.runner import DockerRunner
from src.orchestration.tool_loop import run_tool_loop
from tests.test_test_preconditions import APP,BAD

def main():
 settings=load_settings(ROOT)
 if settings.provider!='deepseek':raise ValueError('Use configured real DeepSeek')
 identity=uuid4().hex;directory=ROOT/'runs/precondition_checks'/identity;work=directory/'work';work.mkdir(parents=True)
 (work/'app.py').write_text(APP,encoding='utf-8')
 bad=BAD.replace(' def book(self, room):'," def setUp(self):\n  from app import app,bookings\n  bookings.clear();self.client=app.test_client()\n def book(self, room):")+'\nif __name__=="__main__":unittest.main()\n'
 (work/'test_case.py').write_text(bad,encoding='utf-8')
 task=Task('Validate the provided app.py. POST /book creates one booking per room and returns 201, duplicate room returns 409; GET /count returns the count of successful bookings. Start by running the existing test_case.py, then inspect runtime feedback and fix only the test. Prove that two distinct successful room bookings produce count 2 and separately test expected duplicate rejection. Do not modify app.py. Run the corrected test and finish.',work,input_files=('app.py',),output_files=('test_case.py',),validator='agent',id=identity)
 tools=('read_file','write_file','update_file','run_python');context=ExecutionContext(identity,'tester','fixture-check',1,tools)
 agent=create_agent(settings.provider,settings);human=HumanApprovalService(ApprovalStore(directory/'approval.sqlite'))
 executor=ToolExecutor(work,human,runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1'),allowed_tools=tools,read_only_paths=(work/'app.py',))
 result=run_tool_loop(task,agent,executor,context,max_steps=12,allow_defect_reports=True,inherited_draft_digests={'test_case.py':hashlib.sha256((work/'test_case.py').read_bytes()).hexdigest()})
 (directory/'state.json').write_text(json.dumps({'task':{'goal':task.goal,'id':identity},'result':result},ensure_ascii=False),encoding='utf-8')
 report={'provider':settings.provider,'model':settings.model,'directory':str(directory),'status':result['status'],'request_id':result.get('request_id'),'business_unchanged':(work/'app.py').read_text(encoding='utf-8')==APP,'events':[{'action':e['action'],'status':e.get('status'),'error':e.get('result',{}).get('error','')[:1200]} for e in result['events']]}
 (ROOT/'docs/evidence/test-preconditions-real-deepseek.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
