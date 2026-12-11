"""Fixed externally labeled natural-language routing cases; no tool action executes."""
import json,time,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.conversation_service import route_request
cases=[
 {'text':'First explain the design; do not build anything yet.','kind':'discuss','kwargs':{}},
 {'text':'What is a minimum heap?','kind':'answer','kwargs':{}},
 {'text':'How far have you got?','kind':'progress','kwargs':{'run_id':'active','active_task':{'run_id':'active','status':'RUNNING'}}},
 {'text':'Please add a troubleshooting checklist while keeping the original sections.','kind':'change','kwargs':{'run_id':'active','active_task':{'run_id':'active','status':'RUNNING'}}},
 {'text':'Pause the agent work after the current operation, not the application.','kind':'pause','kwargs':{'run_id':'active','active_task':{'run_id':'active','status':'RUNNING'}}},
 {'text':'Please continue the paused task.','kind':'resume','kwargs':{'run_id':'active','active_task':{'run_id':'active','status':'WAITING_HUMAN'}}},
 {'text':'Use the inventory report, not the workshop guide, and add stock warnings.','kind':'continue','target':'inventory','kwargs':{'candidates':[('inventory','Inventory report and stock quantities'),('workshop','Workshop organizer guide')]}},
 {'text':'Yes, use SQLite and a name field without login; go ahead.','kind':'new','contains':'Build a shared meeting room app','kwargs':{'pending':{'request':'Build a shared meeting room app','question':'Shared SQLite and login?','answers':[]}}},
]
cases.extend([
 {'text':'做到哪了？另外增加导出 CSV，保留已有要求。','kind':'change','kwargs':{'run_id':'active','active_task':{'run_id':'active','status':'RUNNING'}}},
 {'text':'Try the same update again, keeping the original verified version as its base.','kind':'continue','target':'verified','kwargs':{'run_id':'failed','candidates':[('verified','Verified workshop guide before the failed update')],'pending':{'request':'Add a troubleshooting checklist to the workshop guide','question':'Previous update failed; retry?','answers':[]}}},
 {'text':'Use a shared SQLite database and a simple name field; no login. Please proceed.','kind':'new','contains':'Build a shared room booking app','kwargs':{'pending':{'request':'Build a shared room booking app','question':'Shared database or local? Login?','answers':[]}}},
])
report={'scope' :'Fixed labeled routing cases only; not a population accuracy estimate or task completion benchmark','cases':[]}
for c in cases:
 kw=dict(c['kwargs']);run=kw.pop('run_id',None);t=time.monotonic()
 try:
  result=route_request(c['text'],run,**kw)
  passed=bool(result and result['kind']==c['kind'] and ('target' not in c or result.get('target_run')==c['target']) and ('contains' not in c or c['contains'] in result.get('request','')))
  report['cases'].append({'request':c['text'],'expected_kind':c['kind'],'expected_target':c.get('target'),'actual':result,'passed':passed,'seconds':time.monotonic()-t})
 except Exception as e:report['cases'].append({'request':c['text'],'error':str(e),'passed':False})
report['passed']=sum(c['passed'] for c in report['cases']);report['total']=len(cases)
report['wrong_target_selections']=sum(c.get('expected_target') is not None and (c.get('actual') or {}).get('target_run')!=c['expected_target'] for c in report['cases'])
report['unnecessary_clarifications']=sum((c.get('actual') or {}).get('kind')=='clarify' for c in report['cases'])
Path('docs/evidence/conversation-expanded-routing-20261208.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False),flush=True)
