"""Explicit run/agent-scoped structured grants for read-only test snapshots."""
import hashlib
import json
import os
import re

GRANT_PREFIX = "grant:"
DEFAULT_MAX_TIMEOUT = 30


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
    sandbox = binding.get('sandbox', {})
    return {
        'task_id': identity.get('task_id'),
        'agent_id': identity.get('agent_id'),
        'entry': entry,
        'phase': binding.get('phase'),
        'sandbox': {
            'network': sandbox.get('network'),
            'root_readonly': sandbox.get('root_readonly'),
            'cap_drop': sandbox.get('cap_drop'),
            'no_new_privileges': sandbox.get('no_new_privileges'),
        },
    }


def build_structured_grant(*, task_id=None, agent_id=None, entry=None, max_timeout=DEFAULT_MAX_TIMEOUT):
    """Build a structured, auditable approval grant scoped to safe read-only test re-runs."""
    grant = {
        "version": 1,
        "scope": "current_run",
        "tool": "run_python",
        "network": "none",
        "filesystem": "readonly_temp_only",
        "max_timeout": int(max_timeout) if isinstance(max_timeout, int) and max_timeout > 0 else DEFAULT_MAX_TIMEOUT,
        "allow_reuse": True,
        "expires": "task_finished",
    }
    if task_id:
        grant["task_id"] = task_id
    if agent_id:
        grant["agent_id"] = agent_id
    if entry:
        grant["entry"] = entry
    return grant


def serialize_structured_grant(grant):
    return GRANT_PREFIX + json.dumps(grant, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def parse_structured_grant(reason):
    """Parse a structured grant from a persisted approval reason (with legacy tag compatibility)."""
    if not isinstance(reason, str) or not reason.strip():
        return None
    idx = reason.find(GRANT_PREFIX)
    if idx != -1:
        raw = reason[idx + len(GRANT_PREFIX):].strip()
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw)
            if isinstance(obj, dict) and obj.get("version") == 1:
                return obj
        except ValueError:
            return None
    if "[reuse_safe_tests]" in reason:
        return build_structured_grant()
    return None


def validate_structured_grant(grant, context, binding, *, findings=(), prior_findings=()):
    """Verify all security boundaries (scope, tool, network, filesystem, timeout, AST findings)."""
    if not isinstance(grant, dict) or grant.get("allow_reuse") is not True:
        return False
    if grant.get("scope") != "current_run" or grant.get("expires") != "task_finished":
        return False
    if grant.get("tool") != "run_python":
        return False
    if grant.get("network") != "none" or grant.get("filesystem") != "readonly_temp_only":
        return False
    if not _is_strict_readonly_sandbox(binding):
        return False
    if grant.get("task_id") and grant["task_id"] != context.task_id:
        return False
    if grant.get("agent_id") and grant["agent_id"] != context.agent_id:
        return False
    if grant.get("entry") and grant["entry"] != binding.get("entry"):
        return False
    max_timeout = grant.get("max_timeout")
    actual_timeout = (binding.get("sandbox") or {}).get("timeout_seconds")
    if isinstance(max_timeout, int) and isinstance(actual_timeout, (int, float)) and actual_timeout > max_timeout:
        return False
    return _normalize_findings(findings) <= _normalize_findings(prior_findings)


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
    for request in requests:
        if request.get('action_name')!='run_python' or request.get('requesting_agent_id')!=context.agent_id:continue
        if request.get('status') not in {'APPROVED','REJECTED'}:continue
        prior=json.loads((request.get('action') or {}).get('runtime_binding','{}'))
        if _safe_retest_key(prior)!=retest_key:continue
        if request['status']=='REJECTED':return None
        grant = parse_structured_grant(request.get('reason'))
        if grant is None and env_reuse:
            grant = build_structured_grant(
                task_id=context.task_id,
                agent_id=context.agent_id,
                entry=prior.get('entry'),
            )
        if grant is None:
            continue
        prior_findings = _question_findings(request.get('question',''))
        if validate_structured_grant(grant, context, binding, findings=findings, prior_findings=prior_findings):
            return request['id']
    return None
