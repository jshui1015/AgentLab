import json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs,deployments
from src.application.conversation_service import store,queued_changes,change_goal,execute_continuation,finish_changes,record_result
from src.application.delivery_view import context,card
source=json.loads((ROOT/'docs/evidence/delivery-versions-final-20261208.json').read_text(encoding='utf-8'))
p=ROOT/'docs/evidence/delivery-rollback-live-20261209.json'
if p.exists():raise ValueError('Evidence exists')
parent=source['upgrade_run_id'];changes=queued_changes(parent)
assert changes,'No queued changes to apply'
record={'parent_run_id':parent,'conversation_id':source['session_id'],'change_message_ids':[c['message_id'] for c in changes],'fault':'Inject deployed browser acceptance infrastructure failure only; no generated source or Graph status edits'}
with patch('src.evaluation.browser_acceptance.check_deployed_entries',return_value={'success':False,'infrastructure_error':True,'error':'Injected candidate browser infrastructure failure','features':[]}):
 result=execute_continuation(change_goal(changes),parent,allowed_run_ids={parent})
finish_changes(changes,result)
for row in changes:record_result(row['conversation_id'],row['message_id'],result)
identity=result['run_id'];record.update(candidate_run_id=identity,workflow=result['status'],deployment=deployments.status(identity,force=True),resolved=context(identity),card=card(identity))
record['checks']={'source_passed':result['status']=='SUCCEEDED','deployment_rejected':record['deployment']['status']=='FAILED','rollback_completed':(record['deployment'].get('upgrade') or {}).get('status')=='ROLLED_BACK','source_and_instance_separate':record['resolved']['source_run_id']==identity and record['resolved']['available_run_id']==parent}
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(record['checks'],flush=True)
assert all(record['checks'].values()),record['checks']
