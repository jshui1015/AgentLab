"""Real API target correction across two deliveries in one chat."""
import json,time,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant
from src.application import runs
from src.application.conversation_service import store
p=ROOT/'docs/evidence/conversation-two-deliveries-final-20261208.json'
if p.exists():raise ValueError('Evidence exists')
s=create_assistant();record={'session_id':s.session_id,'turns':[]}
for text in [
 'Create inventory.md as an English stock report using only these records: pens 10, notebooks 5. No web search, code, or other files.',
 'Create a separate new document, workshop.md, unrelated to the stock report. Write a short English organizer checklist for check-in and cancellation. Do not change inventory.md.',
 'I want to add a low-stock warning to the inventory report, not the workshop checklist. First explain the change and wait; do not create or modify files yet.',
 'Go ahead with that change to inventory.md only. Flag quantities below 6 as low stock, keep the supplied quantities unchanged, and leave the workshop checklist untouched.']:
 t=time.monotonic();answer=s.reply(text)
 record['turns'].append({'user':text,'answer':answer,'seconds':time.monotonic()-t,'latest_run_id':s.latest_run_id()})
 record['state']=store().load('chat:'+s.session_id)
 p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
 print(record['turns'][-1]['latest_run_id'],flush=True)
record['status']=runs.get_run_status(s.latest_run_id())['status']
p.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
