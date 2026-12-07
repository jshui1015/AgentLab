"""Three fixed-version live software replays; never silently retries a failed run."""
import argparse,hashlib,json,subprocess,sys,zipfile
from uuid import uuid4
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/evidence/software-stability-20261205'
REPLY='Use a shared server-side web application with central SQLite and server-enforced conflict prevention. Four meeting rooms, approximately 20 users, 30-minute slots, booker name only, no login. Please proceed with implementation and independent verification. These are simulated test requirements.'
def files():
 return sorted(p for name in ('src','scripts','tests','docker','tasks','Mid_Test') for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix.lower() in {'.py','.json','.md','.txt','.html','.css','.js',''} )
def hashes():return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files()}
def freeze():
 OUT.mkdir(parents=True,exist_ok=True)
 if (OUT/'freeze.json').exists():raise ValueError('Freeze already exists; do not overwrite')
 snapshot=hashes()
 head=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip()
 archive=ROOT/'runs'/(OUT.name+'-source-'+uuid4().hex+'.zip')
 with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
  for path in snapshot:z.write(ROOT/path,path)
 (OUT/'freeze.json').write_text(json.dumps({'created_at':datetime.now(timezone.utc).isoformat(),'head':head,'files':snapshot,'archive':str(archive),'policy':'No runtime/source edits during three rounds; failed rounds remain failed; memory uses normal entry defaults'},indent=2),encoding='utf-8')
 print('Frozen',len(snapshot),'files')
def check():
 original=json.loads((OUT/'freeze.json').read_text(encoding='utf-8'))['files']
 current=hashes()
 # tasks/generated contains run inputs created by the application, not runtime source.
 current={k:v for k,v in current.items() if k in original or not k.startswith('tasks/generated/')}
 if current!=original:raise ValueError('Frozen code changed: '+str([p for p in original.keys()|current.keys() if original.get(p)!=current.get(p)]))
def run(round_no,task_no,option=None):
 args=[sys.executable,'scripts/midtest_continuous.py','--scenario','software','--task',str(task_no),'--report',str(OUT/f'round-{round_no}.json')]
 if option=='reply':args+=['--reply',REPLY]
 if option=='resume':args+=['--resume']
 check();subprocess.run(args,cwd=ROOT,check=True);check()
def main():
 global OUT
 p=argparse.ArgumentParser();p.add_argument("--output-dir",type=Path);p.add_argument('--freeze',action='store_true');p.add_argument('--resume',action='store_true');a=p.parse_args()
 if a.output_dir:OUT=a.output_dir.resolve()
 if a.freeze:freeze();return
 check()
 for number in range(1,4):
  path=OUT/f'round-{number}.json'
  for task in (1,2):
   data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
   tasks=data.get('scenarios',{}).get('software',{}).get('tasks',{})
   if task==2 and tasks.get('1',{}).get('status')!='SUCCEEDED':break
   status=tasks.get(str(task),{}).get('status')
   if status in {'SUCCEEDED','FAILED','CANCELLED'}:continue
   if status in {'WAITING_APPROVAL','WAITING_HUMAN','UNKNOWN'}:
    if not a.resume:print('PAUSED',number,task,status,flush=True);return
    run(number,task,'resume');a.resume=False
   elif status=='NEEDS_CLARIFICATION':run(number,task,'reply')
   elif status=='RUNNING':raise ValueError('Existing run still active or interrupted; inspect checkpoint first')
   else:run(number,task)
   data=json.loads(path.read_text(encoding='utf-8'));record=data['scenarios']['software']['tasks'][str(task)]
   if record['status']=='NEEDS_CLARIFICATION':
    run(number,task,'reply');record=json.loads(path.read_text(encoding='utf-8'))['scenarios']['software']['tasks'][str(task)]
   if record['status'] not in {'SUCCEEDED','FAILED','CANCELLED'}:print('PAUSED',number,task,record['status'],record.get('run_id'),flush=True);return
 print('THREE_ROUNDS_FINISHED',flush=True)
if __name__=='__main__':main()
