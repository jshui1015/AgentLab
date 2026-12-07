"""Live Mid_Test replay, same group per scenario; approvals never bypassed."""
import argparse,json,re,sys,time
from pathlib import Path
from uuid import uuid4
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import scenarios,group_tasks,runs
REPORT=ROOT/'docs/evidence/midtest-continuous-20261204.json'
FOLDERS={'software':'scenario_1_software_engineering 2','newsroom':'scenario_2_newsroom 2','fund':'scenario_3_securities_fund 2'}
def save(record):REPORT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
def main():
 global REPORT
 p=argparse.ArgumentParser();p.add_argument('--report',type=Path);p.add_argument('--scenario',choices=FOLDERS,required=True);p.add_argument('--task',type=int,choices=[1,2],required=True);p.add_argument('--reply');p.add_argument('--resume',action='store_true');a=p.parse_args()
 if a.report:REPORT=a.report.resolve()
 record=json.loads(REPORT.read_text(encoding='utf-8')) if REPORT.exists() else {'date':datetime.now(timezone.utc).date().isoformat(),'provider':'configured DeepSeek','scope':'Fresh six original Mid_Test tasks, same group within each scenario. Actual clarifications and reviewed approvals recorded.','scenarios':{}}
 scenario=record['scenarios'].get(a.scenario)
 if scenario is None:
  group,conversation=scenarios.create_group(roles_file=ROOT/'Mid_Test'/FOLDERS[a.scenario]/'01_role_initialization.md');scenario={'group_id':group,'conversation_id':conversation,'tasks':{}};record['scenarios'][a.scenario]=scenario;save(record)
 if a.task==2:
  prior=scenario['tasks'].get('1',{}).get('status')
  if prior!='SUCCEEDED' and not (a.scenario!='software' and prior in {'FAILED','CANCELLED'}):raise ValueError('Finish Task 1 first; software Task 2 requires verified booking artifacts')
 task=scenario['tasks'].setdefault(str(a.task),{'turns':[],'status':'NOT_STARTED'})
 if a.resume:
  start=time.monotonic();result=runs.resume_run(task['run_id']);task.setdefault('resumes',[]).append({'status':result['status'],'seconds':time.monotonic()-start})
 else:
  if not a.reply and task['turns']:raise ValueError('Already submitted; use --reply or --resume, never silently repeat')
  source=(ROOT/'Mid_Test'/FOLDERS[a.scenario]/('02_task_1.md' if a.task==1 else '03_task_2.md')).read_text(encoding='utf-8')
  text=a.reply or re.search(r'```text\s*(.*?)```',source,re.S)[1].strip()
  turn={'user':text,'message_id':uuid4().hex,'status':'RUNNING'};task['turns'].append(turn);task['status']='RUNNING';save(record)
  start=time.monotonic();result=group_tasks.launch_auto(scenario['group_id'],'human:user',scenario['conversation_id'],text,turn['message_id'],on_started=lambda run_id:started(record,task,run_id));turn.update(result={k:v for k,v in result.items() if k in {'run_id','status','clarification','error','content'}},seconds=time.monotonic()-start,status='RETURNED')
 task['status']=result['status'];task['run_id']=result.get('run_id') or task.get('run_id')
 if task.get('run_id'):
  task['metrics']=runs.get_run_metrics(task['run_id'])
 save(record);print(json.dumps({'scenario':a.scenario,'task':a.task,**{k:result.get(k) for k in ('run_id','status','clarification','error')}},ensure_ascii=False),flush=True)
def started(record,task,run_id):task['run_id']=run_id;save(record)
if __name__=='__main__':main()
