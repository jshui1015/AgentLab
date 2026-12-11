import json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs,deployments,human_requests
from src.application.conversation_service import store,record_result
from src.application.delivery_view import context,card
old=json.loads((ROOT/'docs/evidence/delivery-rollback-live-20261209.json').read_text(encoding='utf-8'));identity=old['candidate_run_id']
p=ROOT/'docs/evidence/delivery-rollback-completed-20261209.json'
if p.exists():raise ValueError('Evidence exists')
approved=[]
for req in human_requests.list_requests(identity):
 if req['status']=='PENDING':human_requests.decide_approval(identity,req['id'],'approve');approved.append(req['action_digest'])
with patch('src.evaluation.browser_acceptance.check_deployed_entries',return_value={'success':False,'infrastructure_error':True,'error':'Injected candidate browser infrastructure failure','features':[]}):result=runs.resume_run(identity)
key='chat:'+old['conversation_id']
for row in store().messages(key):
 if row['message_id'] in old['change_message_ids']:record_result(key,row['message_id'],result)
record={'parent_run_id':old['parent_run_id'],'candidate_run_id':identity,'workflow':result['status'],'approval_digests':approved,'fault':old['fault'],'deployment':deployments.status(identity,force=True),'resolved':context(identity),'card':card(identity)}
record['checks']={'source_passed':result['status']=='SUCCEEDED','deployment_rejected':record['deployment']['status']=='FAILED','rollback_completed':(record['deployment'].get('upgrade') or {}).get('status')=='ROLLED_BACK','source_and_instance_separate':record['resolved']['source_run_id']==identity and record['resolved']['available_run_id']==record['parent_run_id']}
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(record['checks'],flush=True);assert all(record['checks'].values())
