"""Explicit run/agent-scoped grants for byte-identical, read-only test snapshots."""
import hashlib
import json
import os


def fingerprint(binding):
    scope=binding.get('reuse_scope')
    sandbox=binding.get('sandbox',{})
    if not scope or scope.get('version')!=1 or binding.get('writable_outputs') or binding.get('output_state'):
        return None
    if sandbox.get('network')!='none' or sandbox.get('root_readonly') is not True or sandbox.get('cap_drop')!='ALL' or sandbox.get('no_new_privileges') is not True:
        return None
    identity=binding.get('identity',{})
    stable={k:v for k,v in binding.items() if k not in {'workspace','code_previews','identity'}}
    stable['identity']={'task_id':identity.get('task_id'),'agent_id':identity.get('agent_id')}
    return hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()


def find_grant(human,context,binding):
    if os.environ.get("AGENTLAB_PYTHON_APPROVAL","risk") != "risk":return None
    digest=fingerprint(binding)
    if not digest:return None
    for request in reversed(human.list_requests(context.task_id,None)):
        if request.get('action_name')!='run_python' or request.get('requesting_agent_id')!=context.agent_id:continue
        if request.get('status') not in {'APPROVED','REJECTED'}:continue
        prior=json.loads((request.get('action') or {}).get('runtime_binding','{}'))
        if fingerprint(prior)!=digest:continue
        if request['status']=='REJECTED':return None
        execution=human.store.find_execution_for_request(request['id'])
        if execution and execution['status']=='SUCCEEDED':return request['id']
    return None
