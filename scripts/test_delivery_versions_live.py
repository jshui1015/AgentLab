"""Real API and Docker versions; final deployment uses an explicit injected acceptance fault."""
import json,sys,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant
from src.application import runs,deployments
from src.application.delivery_view import context,card
p=ROOT/'docs/evidence/delivery-versions-retest-20261208.json'
if p.exists():raise ValueError('Evidence exists')
session=create_assistant();record={'session_id':session.session_id,'turns':[],'fault_injection':'Third candidate only: deployed feature-entry acceptance returns infrastructure failure. No generated source or Graph states are edited.'}
def save():p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
prompts=[
 'Create a single offline index.html with the visible title Workshop Agenda and a list containing exactly Registration and Closing. Use only inline CSS, no JavaScript or external assets. Deploy automatically and provide the page link.',
 'Add a visible footer saying Step-free access is available. Preserve the existing title and agenda. Update the same application and provide the updated page link.',
 'Add a second visible footer line saying Contact the organizer for assistance. Keep the existing title, agenda and step-free access note. Update the same application.']
for i,text in enumerate(prompts):
 t=time.monotonic()
 if i==2:
  with patch('src.evaluation.browser_acceptance.check_deployed_entries',return_value={'success':False,'infrastructure_error':True,'error':'Injected candidate browser infrastructure failure','features':[]}):answer=session.reply(text)
 else:answer=session.reply(text)
 identity=session.latest_run_id();record['turns'].append({'user':text,'answer':answer,'run_id':identity,'seconds':time.monotonic()-t,'workflow':runs.get_run_status(identity)['status'],'deployment':deployments.status(identity,force=True),'resolved':context(identity),'card':card(identity)})
 save();print(i,identity,record['turns'][-1]['deployment']['status'],flush=True)
record['checks']={'all_graphs_succeeded':all(t['workflow']=='SUCCEEDED' for t in record['turns']),
 'candidate_rejected':record['turns'][2]['deployment']['status']=='FAILED',
 'old_version_still_available':record['turns'][2]['resolved']['available_run_id']==record['turns'][1]['run_id'],
 'source_version_is_newest':record['turns'][2]['resolved']['source_run_id']==record['turns'][2]['run_id'],
 'stable_identity':len({t['resolved']['delivery_id'] for t in record['turns']})==1}
save();assert all(record['checks'].values()),record['checks']
