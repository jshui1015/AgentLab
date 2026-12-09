import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import json
from pathlib import Path
from src.application.assistant import resume_assistant
from src.application import runs
p=Path('docs/evidence/resume-restart-paused-20261209.json');r=json.loads(p.read_text(encoding='utf-8'))
s=resume_assistant(r['session_id']);text='Continue the paused update now, using the saved requirements.';answer=s.reply(text)
r['messages'].append({'user':text,'answer':answer,'process':'fresh Python process after pause process exited'})
r['after_resume']=runs.get_run_status(r['run_id']);r['latest_run_id']=s.latest_run_id();p.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print(r['after_resume']['status'],flush=True)
