"""Report objective 4-layer validation separately from workflow state; absence is not a pass."""
from src.evaluation.layered_verification import evaluate_layers


def summarize(
    results,
    workflow_status,
    *,
    output_files=(),
    goal="",
    workspace=None,
    delivery_integrity=None,
    artifacts=None,
    objective_grade=None,
):
    checks=[]
    for node, result in (results or {}).items():
        if not isinstance(result,dict): continue
        for key in ('external_acceptance','browser_acceptance','behavior_check'):
            evidence=result.get(key)
            if not isinstance(evidence,dict): continue
            details=evidence.get('details',evidence)
            if not isinstance(details, dict):
                checks.append({'node':node,'kind':key,'profile':evidence.get('profile'),
                    'status':'UNVERIFIED','passed':0,'total':0})
                continue
            raw_cases=details.get('cases',details.get('steps',[]))
            cases=[c for c in raw_cases if isinstance(c, dict)] if isinstance(raw_cases, (list, tuple)) else []
            checks.append({'node':node,'kind':key,'profile':evidence.get('profile'),
                'status':'UNVERIFIED' if evidence.get('unverified') or evidence.get('infrastructure_error') else
                         'PASSED' if evidence.get('success') is True else 'FAILED',
                'passed':sum(c.get('passed') is True for c in cases), 'total':len(cases)})
    status=('FAILED' if any(c['status']=='FAILED' for c in checks) else
            'UNVERIFIED' if not checks or any(c['status']=='UNVERIFIED' for c in checks) else 'PASSED')
    layered = evaluate_layers(
        results,
        workflow_status,
        output_files=output_files,
        goal=goal,
        workspace=workspace,
        delivery_integrity=delivery_integrity,
        artifacts=artifacts,
        objective_grade=objective_grade,
    )
    return {
        'workflow_status': workflow_status,
        'artifact_validation': status,
        'checks': checks,
        'scope': 'Configured independent checks only; not proof of all user requirements',
        'task_type': layered['task_type'],
        'delivery_status': layered['delivery_status'],
        'layers': layered['layers'],
        'verification_gaps': layered['verification_gaps'],
    }


def delivery_state(result):
    return result.get("delivery_status") or (result.get("validation_summary") or {}).get("delivery_status")


def verified(result):
    # Records predating layered validation only carry the workflow verdict.
    return result.get("status") == "SUCCEEDED" and delivery_state(result) in {
        None, "DELIVERY_READY", "VERIFICATION_PASSED"}


def deployable(result):
    # A local preview can provide further evidence for incomplete checks.
    return result.get("status") == "SUCCEEDED" and delivery_state(result) != "FAILED"
