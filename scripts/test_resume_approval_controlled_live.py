import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import json,threading,time
from pathlib import Path
from src.application.assistant import resume_assistant
from src.application import runs
p=Path('docs/evidence/resume-approval-controlled-20261209.json')
if p.exists():raise RuntimeError('Evidence exists')
s=resume_assistant('fd93740a275b4f9c8699a49d6fd68620');ready=threading.Event();r={'session_id':s.session_id,'messages':[]}
def save():p.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
def started(run):r['run_id']=run;ready.set();save()
s.on_task_started=started
def send(text,session):
 try:r['messages'].append({'user':text,'answer':session.reply(text)})
 except Exception as e:r['messages'].append({'user':text,'error':str(e)})
 save()
t=threading.Thread(target=send,args=('Add a small label Test application beneath the heading. Preserve all existing agenda and footer text. Deploy the updated page.',s));t.start()
if ready.wait(60):send('Pause the agent task at the next safe boundary, please.',resume_assistant(s.session_id))
t.join();r['before_resume']=runs.get_run_status(r['run_id']);save()
print(r['run_id'],flush=True)

from src.hitl.service import HumanApprovalService,ExecutionContext
from src.orchestration.models import Action
from src.application.human_requests import approval_database_path,decide_approval
run=r['run_id']
request=HumanApprovalService(approval_database_path(run)).request_approval(ExecutionContext(run,'acceptance_fixture','controlled_approval'),Action('run_python',{'path':'verification_tests/controlled_fixture.py'}),'Controlled acceptance fixture: approval gate only; no script will be executed by this request.')
r['controlled_fault']='Injected pending approval on an actually paused real task; verifies gate handling, not tool execution.'
r['request_id']=request['id'];save()
send('Continue the current task please.',resume_assistant(s.session_id))
r['blocked_status']=runs.get_run_status(run)['status'];save()
decide_approval(run,request['id'],'approve','Authorized controlled gate fixture; no new code execution by this synthetic request.')
send('The approval is complete; continue the paused update.',resume_assistant(s.session_id))
r['after_resume']=runs.get_run_status(run);save();print(r['after_resume']['status'],flush=True)
