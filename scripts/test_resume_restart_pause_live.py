import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import json,threading,time
from pathlib import Path
from src.application.assistant import resume_assistant
from src.application import runs
p=Path('docs/evidence/resume-restart-paused-20261209.json')
if p.exists():raise RuntimeError('Evidence exists')
s=resume_assistant('fd93740a275b4f9c8699a49d6fd68620');ready=threading.Event();r={'session_id':s.session_id,'messages':[]}
def save():p.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
def started(run):r['run_id']=run;ready.set();save()
s.on_task_started=started
def send(text,session):
 try:r['messages'].append({'user':text,'answer':session.reply(text)})
 except Exception as e:r['messages'].append({'user':text,'error':str(e)})
 save()
t=threading.Thread(target=send,args=('Add a short footer line: Contact the organizer for assistance. Preserve the title, agenda entries and existing step-free access statement. Keep the same application-relative entry path and deploy the update.',s));t.start()
if ready.wait(60):send('Pause the agent task at the next safe boundary, please.',resume_assistant(s.session_id))
t.join();r['before_resume']=runs.get_run_status(r['run_id']);save()
print(r['run_id'],flush=True)
