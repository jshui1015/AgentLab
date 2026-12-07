"""Live semantic-routing evaluation; classifies requests without controlling applications."""
import argparse,hashlib,json,sys,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.config import load_settings
from src.orchestration.runtime import create_agent
from src.application import app_controls

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cases',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
 cases=json.loads(args.cases.read_text(encoding='utf-8'))
 if not isinstance(cases,list) or not 1<=len(cases)<=64:raise ValueError('Expected 1..64 cases')
 args.output.mkdir(parents=True,exist_ok=True)
 if (args.output/'summary.json').exists():raise ValueError('Preserve prior evaluations; use a new output directory')
 settings=load_settings(ROOT)
 if settings.provider not in {'deepseek','hkgai'}:raise ValueError('A real configured provider is required')
 real=create_agent(settings.provider,settings).client
 class Recorder:
  raw=None
  responses=[]
  def complete_json(self,messages):
   complete=getattr(real,'complete_json',None) or real.complete
   self.raw=complete(messages);self.responses.append(self.raw);return self.raw
  def complete(self,messages):return self.complete_json(messages)
 client=Recorder();results=[]
 paths=['src/application/app_controls.py','src/application/assistant.py','src/application/group_tasks.py'];hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
 for case in cases:
  text=case['request'];state=case['application_status'];active=case['active_task'];history=[{'role':'assistant','content':'The booking application is '+state+'. You can ask here to open, stop or restart it.'}]
  if active:history.append({'role':'assistant','content':'An agent task is also currently running to build a dashboard; the delivered application remains available.'})
  start=time.monotonic();client.raw=None;client.responses=[]
  with patch('src.config.load_settings',return_value=settings),patch('src.orchestration.runtime.create_agent',return_value=SimpleNamespace(client=client)),patch.object(app_controls.deployments,'status',return_value={'status':state,'kind':'flask'}):
   try:actual=app_controls.resolve_intent(text,'associated-delivery',history=history,active_task=active);error=None
   except Exception as exc:actual='ERROR';error=str(exc)
  record={**case,'actual':actual,'passed':actual in case['expected'],'raw_response':client.raw,'raw_responses':list(client.responses),'model_calls':len(client.responses),'error':error,'seconds':time.monotonic()-start};results.append(record)
  (args.output/'real-cases.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:record[k] for k in ['request','actual','passed']},ensure_ascii=False),flush=True)
 summary={'provider':settings.provider,'model':settings.model,'kind':'real API classification; no deployment operations','passed':sum(r['passed'] for r in results),'total':len(results),'source_unchanged':all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in hashes.items()),'source_hashes':hashes,'user_application_changed':False}
 (args.output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary));return 0 if summary['passed']==summary['total'] else 1
if __name__=='__main__':raise SystemExit(main())
