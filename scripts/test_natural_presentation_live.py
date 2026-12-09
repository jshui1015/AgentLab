"""Re-present saved real executions with live API; original execution evidence is immutable."""
import json,time,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs,deployments
from src.application.conversation_presenter import task_result
from src.application.assistant import resume_assistant
source=ROOT/'docs/evidence/natural-reply-multiscenario-retest-20261208.json'
p=ROOT/'docs/evidence/natural-reply-final-audit-20261208.json'
if p.exists():raise ValueError('Evidence exists')
d=json.loads(source.read_text(encoding='utf-8'));report={'source':str(source),'cases':[]}
def save():p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
for case in d['cases']:
 identity=case['run_id'];checkpoint=runs.read_run_checkpoint(identity);task=checkpoint['metadata']['task'];t=time.monotonic()
 answer=task_result({**runs.get_run_status(identity),'run_id':identity,'deployment':deployments.status(identity,inspect_container=False)},task['output_files'],task=task,natural=True)
 audit=[dict(json.loads(f.read_text(encoding='utf-8')),file=str(f)) for f in (ROOT/'runs'/identity/'.presentation').glob('*.json')]
 report['cases'].append({'name':case['name'],'run_id':identity,'answer':answer,'seconds':time.monotonic()-t,'audit':[{'file':a['file'],'accepted':a['accepted'],'fallback_reason':a.get('fallback_reason')} for a in audit]});save();print(case['name'],flush=True)
session=resume_assistant(d['cases'][0]['session_id']);t=time.monotonic()
question='Why did we choose a standard-library implementation and independent tests? Explain using the decisions recorded in our discussion, and separate any new recommendation from those records.'
report['design_question']={'user':question,'answer':session.reply(question),'seconds':time.monotonic()-t};save()
