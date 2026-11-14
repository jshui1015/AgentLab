"""Task-scoped, one-action permission exceptions; never mutate role grants."""
import ipaddress
import json
from urllib.parse import urlsplit, urlunsplit

from src.tools.web import WebTools


def validate_permission_policy(value):
    if not isinstance(value, dict) or set(value) - {'fetch_url'}:
        raise ValueError('permission_policy 只支持 fetch_url')
    if not value:
        return {}
    rule = value['fetch_url']
    if not isinstance(rule, dict) or set(rule) != {'requestable_domains', 'reason'}:
        raise ValueError('fetch_url 策略必须包含 requestable_domains 和 reason')
    domains = rule['requestable_domains']
    if not isinstance(domains, list) or not domains or len(domains) > 32:
        raise ValueError('requestable_domains 必须是1至32个公开域名')
    clean = []
    for domain in domains:
        if not isinstance(domain, str) or not domain or any(c in domain for c in '/:@*\\?#'):
            raise ValueError('权限域名不能含协议、端口、路径或通配符')
        host = domain.encode('idna').decode('ascii').lower().rstrip('.')
        if ('.' not in host or any(not part or len(part)>63 or part.startswith('-') or part.endswith('-')
                or not all(c.isalnum() or c=='-' for c in part) for part in host.split('.'))
                or host.endswith(('.local', '.localhost', '.internal'))):
            raise ValueError('必须配置明确的公开域名')
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError('权限范围必须是域名，不能是IP地址')
        clean.append(host)
    if not isinstance(rule['reason'], str) or not rule['reason'].strip() or len(rule['reason']) > 500:
        raise ValueError('权限申请原因必须为1至500字字符串')
    return {'fetch_url': {'requestable_domains': sorted(set(clean)), 'reason': rule['reason'].strip()}}


def normalize_url(url):
    if not isinstance(url, str) or any(c.isspace() or ord(c)<32 or c=='\\' for c in url):
        raise ValueError('URL 不能含空白、控制符或反斜线')
    WebTools._validate_url(url)
    parsed = urlsplit(url)
    host = parsed.hostname.encode('idna').decode('ascii').lower().rstrip('.')
    port = parsed.port
    if port not in (None, 443 if parsed.scheme == 'https' else 80):
        raise ValueError('单次抓取只允许HTTP/HTTPS默认端口')
    return urlunsplit((parsed.scheme, host, parsed.path or '/', parsed.query, ''))


def permission_scope(executor, context, action, arguments):
    """Return None for default permission, a bound scope for requestable, or raise."""
    restricted = action.name == 'fetch_url' and 'fetch_url' in executor.permission_policy
    if restricted:
        if (context.task_id != executor.permission_task_id or context.agent_id != 'coder'
                or not context.subtask_id or executor.execution_phase != 'coder'):
            raise ValueError('当前角色、任务或执行阶段禁止申请 fetch_url')
        url = normalize_url(arguments['url'])
        rule = executor.permission_policy['fetch_url']
        if urlsplit(url).hostname not in rule['requestable_domains']:
            raise ValueError('抓取目标不在任务允许申请的公开域名范围内')
        # No fake-IP override for permission exceptions. Rechecked at actual connect.
        WebTools._validate_url(url, resolve=True, allow_fake_ip=False)
        return {'policy': 'one-action-fetch-v1', 'task_id': context.task_id,
                'subtask_id': context.subtask_id, 'agent_id': context.agent_id,
                'attempt': context.attempt, 'phase': executor.execution_phase,
                'tool': action.name, 'target': url, 'workspace': str(executor.workspace),
                'parameters': {'url': url, 'max_chars': arguments['max_chars']},
                'reason': rule['reason'], 'requestable_domains': rule['requestable_domains'],
                'redirect_scope': 'exact-url', 'uses': 1}
    if context.allowed_tools is not None and action.name not in context.allowed_tools:
        raise ValueError('Agent 未被授予工具权限：' + action.name)
    if action.name not in executor.allowed_tools:
        raise ValueError('运行时未启用工具：' + action.name)
    return None


def bind_permission(action, scope):
    from src.orchestration.models import Action
    if scope is None:
        return action
    return Action(action.name, {**action.arguments, 'permission_binding': json.dumps(
        scope, ensure_ascii=False, sort_keys=True, separators=(',', ':'))})
