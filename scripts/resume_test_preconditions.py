import argparse,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.config import load_settings
from src.orchestration.runtime import create_agent
from src.orchestration.models import Task
from src.orchestration.tool_loop import run_tool_loop
from src.hitl.service import HumanApprovalService,ExecutionContext
from src.hitl.store import ApprovalStore
from src.tools.executor import ToolExecutor
from src.sandbox.runner import DockerRunner
from tests.test_test_preconditions import APP
p=argparse.ArgumentParser();p.add_argument('--approve',required=True);p.add_argument('--reason',required=True);args=p.parse_args()
report=ROOT/'docs/evidence/test-preconditions-real-deepseek.json';r=json.loads(report.read_text(encoding='utf-8'));directory=Path(r['directory']);state=json.loads((directory/'state.json').read_text(encoding='utf-8'));work=directory/'work';identity=state['task']['id'];settings=load_settings(ROOT);tools=('read_file','write_file','update_file','run_python')
human=HumanApprovalService(ApprovalStore(directory/'approval.sqlite'));human.decide_approval(identity,args.approve,'approve',args.reason)
r.setdefault('interventions',[]).append({'request_id':args.approve,'reason':args.reason})
task=Task(state['task']['goal'],work,input_files=('app.py',),output_files=('test_case.py',),validator='agent',id=identity)
executor=ToolExecutor(work,human,runner=DockerRunner(image='agentlab-browser-acceptance:1.64.1'),allowed_tools=tools,read_only_paths=(work/'app.py',))
agent=create_agent(settings.provider,settings);result=run_tool_loop(task,agent,executor,ExecutionContext(identity,'tester','fixture-check',1,tools),continuation=state['result']['continuation'],max_steps=12,allow_defect_reports=True)
state['result']=result;(directory/'state.json').write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8');r.update(status=result['status'],request_id=result.get('request_id'),business_unchanged=(work/'app.py').read_text(encoding='utf-8')==APP,generated_test=(work/'test_case.py').read_text(encoding='utf-8'),events=[{'action':e['action'],'status':e.get('status'),'error':e.get('result',{}).get('error','')[:1200]} for e in result['events']]);report.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:r[k] for k in ['status','request_id','business_unchanged']}))
