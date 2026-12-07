"""Per-defect state with runtime-produced retest evidence, not model claims."""
import hashlib
import json
import re


def test_evidence(result):
    events = list(result.get('execution',{}).get('events',[]))
    events += list(result.get('local_verification',{}).get('verification_events',[]))
    events += list(result.get('verification_events',[]))
    # Keep failure history in the run, but judge the latest actual execution of
    # each entry. A different passing entry cannot erase a failed suite.
    latest={}
    for event in events:
        if event.get('action')=='run_python' and isinstance(event.get('result'),dict):
            path=event.get('arguments',{}).get('path')
            if not isinstance(path,str) or not path:return None
            latest[path]=event
    tests=list(latest.values())
    if not tests or not all(e['result'].get('success') is True for e in tests):return None
    return {'scripts':[e.get('arguments',{}).get('path') for e in tests],
            'sha256':hashlib.sha256(json.dumps(tests,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}


def update(ledger,node_id,result,attempt):
    review=result.get('local_verification') or result
    document=review.get('document_review') or {}
    if result.get('success') is True:
        runtime_evidence=test_evidence(result)
        for item in ledger.values():
            if item['reporter']==node_id and item['status']!='RESOLVED':
                evidence=runtime_evidence
                required = re.findall(r'(?:[A-Za-z0-9_./-]*/)?test_[A-Za-z0-9_.-]+\.py', item['command'])
                matches = evidence and all(any(script and (script == name or script.endswith("/"+name)) for script in evidence['scripts']) for name in required)
                if matches and runtime_evidence:
                    linked=[event for event in result.get('verification_events',[])
                        if event.get('origin')=='runtime_defect_retest' and item['id'] in event.get('defect_ids',[])
                        and event.get('result',{}).get('success') is True]
                    if linked:
                        evidence={**runtime_evidence,'defect_id':item['id'],'retest_runs':[
                            {'script':e['arguments']['path'],'execution_id':e.get('execution_id'),
                             'source_sha256':e.get('source_sha256')} for e in linked]}
                previous=item.get('document_review') or {}
                files=item.get('files',[])
                static_match=(not required and files and document.get('kind')=='independent_document_review'
                    and document.get('passed') is True and document.get('attempt')==attempt
                    and previous.get('outputs') and all(path.lower().endswith(('.md','.txt'))
                        and path in document.get('outputs',{}) and path in previous['outputs']
                        and document['outputs'][path]!=previous['outputs'][path] for path in files))
                if static_match:evidence=document;matches=True
                item['status']='RESOLVED' if matches else 'UNVERIFIED'
                item['retest']=evidence if matches else None
                item['retest_attempt']=attempt
        return
    for defect in review.get('defects',[]):
        identity=hashlib.sha256(json.dumps([node_id,defect.get('files'),defect.get('command'),defect.get('expected')],sort_keys=True).encode()).hexdigest()[:16]
        prior=ledger.get(identity,{})
        ledger[identity]={'id':identity,'reporter':node_id,'status':'OPEN','command':defect.get('command',''),
            'expected':defect.get('expected',''),'actual':defect.get('actual',''),'files':defect.get('files',[]),
            'document_review':document,'first_attempt':prior.get('first_attempt',attempt),'last_failure_attempt':attempt,'retest':None,
            'failure_history':prior.get('failure_history',[])+[{'attempt':attempt,'actual':defect.get('actual','')}]}
