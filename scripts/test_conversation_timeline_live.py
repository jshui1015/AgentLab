"""Real API: progress and a queued change during an actual Graph run."""
import json,sys,time,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant,resume_assistant
from src.application import runs
from src.application.conversation_service import store
import argparse
p=argparse.ArgumentParser();p.add_argument('--report',type=Path,required=True);args=p.parse_args()
REPORT=args.report
if REPORT.exists():raise ValueError('Evidence exists')
session=create_assistant();started=threading.Event();record={'session_id':session.session_id,'events':[]}
def save():REPORT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
def notify(run):record.setdefault('original_run_id',run);record.setdefault('run_ids',[]).append(run);started.set();save()
session.on_task_started=notify
def work():
 try:record['final_reply']=session.reply('Create an English operating_guide.md for student workshop organizers. Cover preparation, registration, waiting lists, check-in and cancellations, with a concise checklist for each. Also create handover.md with handover steps. Use no external sources and do not write code.')
 except Exception as e:record['error']=str(e)
 finally:save()
thread=threading.Thread(target=work);thread.start()
if not started.wait(60):raise RuntimeError('Task did not start')
for text in ['How far have you got with the guide?','What stage are you at now? Keep working.']:
 observer=resume_assistant(session.session_id);t=time.monotonic()
 try:answer=observer.reply(text);record['events'].append({'user':text,'reply':answer,'seconds':time.monotonic()-t})
 except Exception as e:record['events'].append({'user':text,'error':str(e)})
 save();print(record['events'][-1],flush=True)
thread.join();record['state']=store().load('chat:'+session.session_id);record['inbox']=store().messages('chat:'+session.session_id);record['metrics']=store().metrics('chat:'+session.session_id)
run=resume_assistant(session.session_id).latest_run_id();record['latest_run_id']=run
if run:record['final_status']=runs.get_run_status(run)['status']
record['restored_history']=resume_assistant(session.session_id).history()
save();print(record.get('final_status'),flush=True)
