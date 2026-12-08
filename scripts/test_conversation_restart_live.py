"""Real API recovery across two Python processes; no generated code edits."""
import json,sys,time,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant,resume_assistant
from src.application import runs
P=ROOT/'docs/evidence/conversation-expanded-restart-retest-20261208.json'
if '--resume' in sys.argv:
 record=json.loads(P.read_text(encoding='utf-8'));session=resume_assistant(record['session_id'])
 text='Use English, keep it under 300 words, and create the agreed Markdown note now.'
 t=time.monotonic();answer=session.reply(text)
 record['turns'].append({'user':text,'answer':answer,'seconds':time.monotonic()-t})
 run=session.latest_run_id();record['run_id']=run;record['status']=runs.get_run_status(run)['status'] if run else 'NO_RUN'
 record['resumed_in_separate_process']=True;P.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
else:
 if P.exists():raise ValueError('Evidence exists')
 session=create_assistant();text='Create a Markdown handover note for a workshop organizer covering check-in and cancellations. Before creating it, ask me which language to use and wait for my answer.'
 t=time.monotonic();answer=session.reply(text)
 record={'session_id':session.session_id,'turns':[{'user':text,'answer':answer,'seconds':time.monotonic()-t}],'run_before_answer':session.latest_run_id()}
 P.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
 subprocess.run([sys.executable,__file__,'--resume'],check=True)
 print(P.read_text(encoding='utf-8'),flush=True)
