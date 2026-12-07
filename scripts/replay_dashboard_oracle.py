"""Offline audit/replay of the retained round-2 dashboard contract; never mutates the run."""
import argparse,copy,hashlib,json,sys
from collections import Counter
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.evaluation.browser_acceptance import check_browser

def audit(config):
    fixtures=[s for s in config['steps'] if s['action']=='api_request' and s.get('method')=='POST' and s['url']=='/api/bookings']
    cancelled={int(s['url'].rsplit('/',1)[1]) for s in config['steps'] if s['action']=='api_request' and s.get('method')=='DELETE'}
    def minute(value):
        h,m=map(int,value.split(':'));return 60*h+m
    records=[dict(s['body'],id=i+1) for i,s in enumerate(fixtures)]
    active=[r for r in records if r['id'] not in cancelled]
    durations=[minute(r['end_time'])-minute(r['start_time']) for r in active]
    days=Counter(datetime.strptime(r['date'],'%Y-%m-%d').weekday() for r in active)
    hours=Counter(h for r in active for h in range(24) if minute(r['start_time'])<(h+1)*60 and minute(r['end_time'])>h*60)
    day=min(days,key=lambda d:(-days[d],d));hour=min(hours,key=lambda h:(-hours[h],h))
    return {'active_minutes':sum(durations),'durations':durations,'active_count':len(active),'cancelled_ids':sorted(cancelled),'busiest_day':['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][day],'busiest_hour':f'{hour:02}:00','records':records}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--case',choices=['duration','final'],default='duration');args=parser.parse_args()
    graph=json.loads((args.run/'graph.json').read_text(encoding='utf-8'))
    original=(graph['invalidated_results'][7]['result'] if args.case=='duration' else graph['results']['qa-verify'])['browser_checks'];config=copy.deepcopy(original);oracle=audit(config)
    # This audit is specific to the preserved five-fixture experiment, not production task routing.
    assert (oracle['durations'],oracle['cancelled_ids'])==(([120,120,60,150],[5]) if args.case=='duration' else ([120,60,120],[4])),oracle
    corrections=[]
    for i,step in enumerate(config['steps']):
        if step['action']=='assert_number' and step['selector']=='#metric-total-minutes' and step['value']==510:
            corrections.append({'step':i+1,'old':510,'new':oracle['active_minutes'],'reason':'Exclude the cancelled 60-minute booking'})
            step['value']=oracle['active_minutes'];step['calculation']={'sum':[{'minutes_between':[r['start_time'],r['end_time']]} for r in oracle['records'] if r['id'] not in oracle['cancelled_ids']]}
        if step['action']=='assert_text' and step['selector'] in {'#metric-busiest-day','#metric-busiest-hour'}:
            value=oracle['busiest_day' if step['selector'].endswith('day') else 'busiest_hour']
            if value!=step['value']:corrections.append({'step':i+1,'old':step['value'],'new':value,'reason':'Independently derive weekday/hour from active fixtures'});step['value']=value
        if step['action']=='assert_api_match' and step['selector']=='body':
            corrections.append({'step':i+1,'old':'assert_api_match body','new':'assert_api_value','reason':'Whole-month API-only oracle after the page was filtered to one day'})
            step['action']='assert_api_value'
    contents={p:text for result in graph['results'].values() for p,text in result.get('artifacts',{}).items()}
    args.output.mkdir(parents=True,exist_ok=True)
    for name,value in [('original-plan.json',original),('corrected-plan.json',config),('oracle.json',oracle),('corrections.json',corrections),('source-hashes.json',{p:hashlib.sha256(t.encode()).hexdigest() for p,t in contents.items()})]:
        (args.output/name).write_text(json.dumps(value,indent=2),encoding='utf-8')
    result=check_browser(contents,{k:v for k,v in config.items() if k in {'path','steps'}},kind=config['framework'],entry=config['entry'])
    (args.output/'browser.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'oracle':oracle,'corrections':corrections,'browser':result},indent=2));return 0 if result['success'] else 1
if __name__=='__main__':raise SystemExit(main())
