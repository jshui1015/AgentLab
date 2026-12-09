import json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs,deployments
from src.application.assistant import resume_assistant
from src.application.conversation_service import record_result,store
from src.application.delivery_view import context,card
old=json.loads((ROOT/'docs/evidence/delivery-versions-retest-20261208.json').read_text(encoding='utf-8'))
p=ROOT/'docs/evidence/delivery-versions-final-20261208.json'
if p.exists():raise ValueError('Evidence exists')
identity=old['turns'][1]['run_id'];result=runs.resume_run(identity)
key='chat:'+old['session_id']
row=next(row for row in store().messages(key) if json.loads(row.get('result') or '{}').get('run_id')==identity and json.loads(row['decision'] or '{}').get('kind')=='continue')
record_result(key,row['message_id'],result)
record={'session_id':old['session_id'],'source':'delivery-versions-retest-20261208.json','recovery':'Approved test resumed through the normal runtime API; a natural-language resume was misclassified as a queued change and is retained in the preceding evidence.','upgrade_run_id':identity,'upgrade_workflow':result['status'],'upgrade_deployment':deployments.status(identity,force=True)}
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print('upgrade',result['status'],record['upgrade_deployment']['status'],flush=True)
if result['status']!='SUCCEEDED' or record['upgrade_deployment']['status']!='RUNNING':raise RuntimeError('Upgrade not ready')
session=resume_assistant(old['session_id'])
with patch('src.evaluation.browser_acceptance.check_deployed_entries',return_value={'success':False,'infrastructure_error':True,'error':'Injected candidate browser infrastructure failure','features':[]}):
 record['candidate_reply']=session.reply('Add a second visible footer line saying Contact the organizer for assistance. Keep the existing title, agenda and step-free access note. Update the same application.')
candidate=session.latest_run_id();record['candidate_run_id']=candidate;record['candidate_workflow']=runs.get_run_status(candidate)['status'];record['candidate_deployment']=deployments.status(candidate,force=True);record['resolved']=context(candidate);record['card']=card(candidate)
record['checks']={'candidate_source_completed':record['candidate_workflow']=='SUCCEEDED','candidate_deployment_failed':record['candidate_deployment']['status']=='FAILED','previous_version_available':record['resolved']['available_run_id']==identity,'new_source_is_current':record['resolved']['source_run_id']==candidate}
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(record['checks'],flush=True)
assert all(record['checks'].values())
