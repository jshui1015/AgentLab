import json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import resume_assistant
from src.application import runs
source=ROOT/'docs/evidence/conversation-two-deliveries-retest-20261208.json'
p=ROOT/'docs/evidence/conversation-real-recovery-20261208.json'
if p.exists():raise ValueError('Evidence exists')
prior=json.loads(source.read_text(encoding='utf-8'));session=resume_assistant(prior['session_id'])
text='Please retry the inventory update we just agreed. Add a low-stock warning below 6, preserve pens 10 and notebooks 5, and leave the separate workshop document unchanged.'
t=time.monotonic();answer=session.reply(text);run=session.latest_run_id()
p.write_text(json.dumps({'source_failure':str(source),'session_id':session.session_id,'user':text,'answer':answer,'seconds':time.monotonic()-t,'run_id':run,'status':runs.get_run_status(run)['status']},ensure_ascii=False,indent=2),encoding='utf-8')
print(run,flush=True)
