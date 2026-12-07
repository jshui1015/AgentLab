"""Report objective validation separately from workflow state; absence is not a pass."""
def summarize(results, workflow_status):
    checks=[]
    for node, result in results.items():
        if not isinstance(result,dict): continue
        for key in ('external_acceptance','browser_acceptance','behavior_check'):
            evidence=result.get(key)
            if not isinstance(evidence,dict): continue
            details=evidence.get('details',evidence)
            cases=details.get('cases',details.get('steps',[]))
            checks.append({'node':node,'kind':key,'profile':evidence.get('profile'),
                'status':'UNVERIFIED' if evidence.get('unverified') or evidence.get('infrastructure_error') else
                         'PASSED' if evidence.get('success') is True else 'FAILED',
                'passed':sum(c.get('passed') is True for c in cases), 'total':len(cases)})
    status=('FAILED' if any(c['status']=='FAILED' for c in checks) else
            'UNVERIFIED' if not checks or any(c['status']=='UNVERIFIED' for c in checks) else 'PASSED')
    return {'workflow_status':workflow_status,'artifact_validation':status,'checks':checks,
            'scope':'Configured independent checks only; not proof of all user requirements'}
