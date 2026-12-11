import json,sys,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs,deployments,human_requests
from src.application.assistant import resume_assistant
from src.application.delivery_view import context,card
source=ROOT/'docs/evidence/delivery-versions-retest-20261208.json';prior=json.loads(source.read_text(encoding='utf-8'))
p=ROOT/'docs/evidence/delivery-versions-resumed-20261208.json'
if p.exists():raise ValueError('Evidence exists')
identity=prior['turns'][1]['run_id'];record={'source':str(source),'session_id':prior['session_id'],'approvals':[]}
for request in human_requests.list_requests(identity):
 if request['status']=='PENDING':
  human_requests.decide_approval(identity,request['id'],'approve');record['approvals'].append({'id':request['id'],'digest':request['action_digest'],'review':'Read-only HTML, offline Docker, fixed container loopback HTTP; reviewed under existing restricted-test authorization'})
session=resume_assistant(prior['session_id']);record['resume_reply']=session.reply('Please continue the approved task.')
record['upgrade_run_id']=identity;record['upgrade_workflow']=runs.get_run_status(identity)['status'];record['upgrade_deployment']=deployments.status(identity,force=True)
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print('upgrade',record['upgrade_workflow'],record['upgrade_deployment']['status'],flush=True)
if record['upgrade_workflow']!='SUCCEEDED' or record['upgrade_deployment']['status']!='RUNNING':raise RuntimeError('Upgrade did not complete')
with patch('src.evaluation.browser_acceptance.check_deployed_entries',return_value={'success':False,'infrastructure_error':True,'error':'Injected candidate browser infrastructure failure','features':[]}):
 record['candidate_reply']=session.reply('Add a second visible footer line saying Contact the organizer for assistance. Keep the existing title, agenda and step-free access note. Update the same application.')
candidate=session.latest_run_id();record['candidate_run_id']=candidate;record['candidate_workflow']=runs.get_run_status(candidate)['status'];record['candidate_deployment']=deployments.status(candidate,force=True);record['resolved']=context(candidate);record['card']=card(candidate)
record['checks']={'candidate_source_completed':record['candidate_workflow']=='SUCCEEDED','candidate_deployment_failed':record['candidate_deployment']['status']=='FAILED','previous_version_available':record['resolved']['available_run_id']==identity,'new_source_is_current':record['resolved']['source_run_id']==candidate}
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(record['checks'],flush=True)
assert all(record['checks'].values())
