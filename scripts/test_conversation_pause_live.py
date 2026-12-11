"""Real API cooperative pause and cross-session natural-language resume."""
import json,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant,resume_assistant
from src.application import runs
from src.application.conversation_service import store
import argparse
p=argparse.ArgumentParser();p.add_argument('--report',type=Path,required=True);args=p.parse_args()
REPORT=args.report
if REPORT.exists():raise ValueError('Evidence exists')
session=create_assistant();started=threading.Event();record={'session_id':session.session_id}
def save():REPORT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
def notify(run):record['run_id']=run;started.set();save()
session.on_task_started=notify
def work():
 try:record['task_reply']=session.reply('Create a concise English workshop_setup.md checklist covering room setup, attendee materials, check-in, emergency contacts and cleanup. Use only Markdown, no external sources and no code.')
 except Exception as e:record['task_error']=str(e)
 finally:save()
t=threading.Thread(target=work);t.start()
if not started.wait(60):raise ValueError('Run did not start')
record['pause_reply']=resume_assistant(session.session_id).reply('Please pause work on this task after the current action. Do not stop any deployed application.');save();print(record['pause_reply'],flush=True)
t.join();record['paused_status']=runs.get_run_status(record['run_id']);save();print(record['paused_status']['status'],flush=True)
if record['paused_status']['status']=='WAITING_HUMAN':
 record['resume_reply']=resume_assistant(session.session_id).reply('Please continue the paused task now.');print(record['resume_reply'],flush=True)
record['final_status']=runs.get_run_status(record['run_id']);record['metrics']=store().metrics('chat:'+session.session_id);save()
