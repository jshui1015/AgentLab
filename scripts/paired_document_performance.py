"""Live same-task paired trial. Uses configured provider; writes only synthetic task evidence."""
import json,os,sys,time
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs
from src.config import load_settings
from src.observability.store import Store

def main():
 settings=load_settings(ROOT)
 if settings.provider!='deepseek':raise ValueError('This experiment requires configured DeepSeek; no provider override')
 folder=ROOT/'tasks'/'performance_pair';folder.mkdir(exist_ok=True)
 (folder/'sales_a.txt').write_text('Books 3\nPens 2\n',encoding='utf-8')
 (folder/'sales_b.txt').write_text('Books 4\nRefund -1\n',encoding='utf-8')
 task={'name':'paired_document','goal':'Read sales_a.txt and sales_b.txt. Sum the amounts for each category across both inputs. Deliver only report.md in English with exact lines Books: <total>, Pens: <total>, Refund: <total>, Grand total: <total>, followed by a short method explanation. No external research, code, or additional deliverables. Independently verify the arithmetic against both input files.',
 'inputs':{'sales_a.txt':'sales_a.txt','sales_b.txt':'sales_b.txt'},'outputs':['report.md'],'validator':'agent','memory_mode':'off',
 'planning':{'scope':'single_coder','required_roles':['coder','verifier'],'needs_research':False,'requires_separate_deliverables':False,'required_dependencies':[],'file_owners':{}}}
 path=folder/'task.json';path.write_text(json.dumps(task,indent=2),encoding='utf-8')
 evidence={'provider':settings.provider,'model':settings.model,'task':task,'memory':'off','workers':1,'max_revisions':1,'pairs':[],'limitation':'Two paired trials describe this fixed synthetic task only; they do not establish stable general speedup.'}
 out=ROOT/'docs/evidence/paired-document-performance-real.json'
 for pair,order in enumerate((('baseline','optimized'),('optimized','baseline')),1):
  row={'pair':pair,'order':list(order),'runs':{}}
  evidence['pairs'].append(row)
  for mode in order:
   enabled='1' if mode=='optimized' else '0'
   os.environ['AGENTLAB_DOC_SHORT_PLAN']=enabled;os.environ['AGENTLAB_BATCH_READS']=enabled
   start=time.monotonic();result=runs.start_run(path,max_revisions=1,max_workers=1,memory_mode='off');elapsed=time.monotonic()-start
   run_id=result['run_id'];workspace=runs.get_run_workspace(run_id)
   report=(workspace/'report.md').read_text(encoding='utf-8') if (workspace/'report.md').exists() else ''
   score=all(value in report for value in ('Books: 7','Pens: 2','Refund: -1','Grand total: 8'))
   trace=Store(workspace/'observability.sqlite',create=False).read()['observations']
   generation=[x for x in trace if x['kind']=='generation'];tools=[x for x in trace if x['kind']=='tool']
   row['runs'][mode]={'run_id':run_id,'status':result['status'],'elapsed_seconds':round(elapsed,3),'external_arithmetic_pass':score,'report':report,'model_calls':len(generation),'model_seconds':round(sum((x['ended_at'] or x['started_at'])-x['started_at'] for x in generation),3),'tools':dict(Counter(x['name'] for x in tools))}
   out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
   print(json.dumps({'pair':pair,'mode':mode,**{k:v for k,v in row['runs'][mode].items() if k!='report'}}),flush=True)
   if result['status']!='SUCCEEDED' or not score:raise RuntimeError('Paired run failed independent scoring; inspect saved evidence')
 return 0
if __name__=='__main__':raise SystemExit(main())
