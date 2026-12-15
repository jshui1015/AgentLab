"""Explicit run/agent-scoped grants for read-only test snapshots."""
import hashlib
import json
import os
import re


def _is_strict_readonly_sandbox(binding):
    scope=binding.get('reuse_scope')
    sandbox=binding.get('sandbox',{})
    if not scope or scope.get('version')!=1 or binding.get('writable_outputs') or binding.get('output_state'):
        return False
    return (sandbox.get('network')=='none' and sandbox.get('root_readonly') is True
            and sandbox.get('cap_drop')=='ALL' and sandbox.get('no_new_privileges') is True)


def _normalize_findings(items):
    return {re.sub(r'\s*\(line \d+\)', '', item.strip()) for item in items if isinstance(item, str) and item.strip()}


def _question_findings(question):
    if not isinstance(question, str) or 'Review findings:\n' not in question:
        return set()
    section = question.split('Review findings:\n', 1)[1].split('\n\n', 1)[0]
    lines = [line[2:].strip() for line in section.splitlines() if line.startswith('- ')]
    return _normalize_findings(lines)


def _safe_retest_key(binding):
    if not _is_strict_readonly_sandbox(binding):
        return None
    from src.sandbox.execution_snapshot import is_test_entry
    entry = binding.get('entry', '')
    if not isinstance(entry, str) or not is_test_entry(entry):
        return None
    identity = binding.get('identity', {})
    return {
        'task_id': identity.get('task_id'),
        'agent_id': identity.get('agent_id'),
        'entry': entry,
        'phase': binding.get('phase'),
        'sandbox': binding.get('sandbox', {}),
    }


def fingerprint(binding):
    if not _is_strict_readonly_sandbox(binding):
        return None
    identity=binding.get('identity',{})
    stable={k:v for k,v in binding.items() if k not in {'workspace','code_previews','identity'}}
    stable['identity']={'task_id':identity.get('task_id'),'agent_id':identity.get('agent_id')}
    return hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()


def find_grant(human,context,binding,*,findings=()):
    if os.environ.get("AGENTLAB_PYTHON_APPROVAL","risk") != "risk":return None
    digest=fingerprint(binding)
    if not digest:return None
    requests = list(reversed(human.list_requests(context.task_id,None)))
    for request in requests:
        if request.get('action_name')!='run_python' or request.get('requesting_agent_id')!=context.agent_id:continue
        if request.get('status') not in {'APPROVED','REJECTED'}:continue
        prior=json.loads((request.get('action') or {}).get('runtime_binding','{}'))
        if fingerprint(prior)!=digest:continue
        if request['status']=='REJECTED':return None
        execution=human.store.find_execution_for_request(request['id'])
        if execution and execution['status']=='SUCCEEDED':return request['id']
    env_reuse = os.environ.get("AGENTLAB_REUSE_SAFE_TEST_APPROVAL","").strip().lower() in {"1","true","yes","on"}
    retest_key = _safe_retest_key(binding)
    if not retest_key:
        return None
    current_findings = _normalize_findings(findings)
    for request in requests:
        if request.get('action_name')!='run_python' or request.get('requesting_agent_id')!=context.agent_id:continue
        if request.get('status') not in {'APPROVED','REJECTED'}:continue
        prior=json.loads((request.get('action') or {}).get('runtime_binding','{}'))
        if _safe_retest_key(prior)!=retest_key:continue
        if request['status']=='REJECTED':return None
        opted_in = env_reuse or (isinstance(request.get('reason'), str) and '[reuse_safe_tests]' in request['reason'])
        if not opted_in:
            continue
        prior_findings = _question_findings(request.get('question',''))
        if current_findings <= prior_findings:
            return request['id']
    return None
