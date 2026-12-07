"""Natural-language Mid_Test acceptance: persisted turns, no silent approval bypass."""
import json,sys,time,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant

def main():
 session=create_assistant()
 source=(ROOT/'Mid_Test/scenario_1_software_engineering 2/02_task_1.md').read_text(encoding='utf-8')
 question=re.search(r'```text\s*(.*?)```',source,re.S)[1].strip()
 out=ROOT/'docs/evidence/midtest-conversation-acceptance.json'
 record={'status':'RUNNING','default':{'session_id':session.session_id,'turns':[]},'custom':{'status':'NOT_STARTED'},'completion_claim':False}
 out.write_text(json.dumps(record,indent=2),encoding='utf-8')
 start=time.monotonic();answer=session.reply(question)
 record['default']['turns'].append({'user':question,'assistant':answer,'elapsed_seconds':round(time.monotonic()-start,3)})
 record['default']['latest_run_id']=session.latest_run_id()
 record['status']='FIRST_TURN_RECORDED'
 out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(record,ensure_ascii=False),flush=True)
if __name__=='__main__':main()
