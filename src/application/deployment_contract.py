"""Validated deployment manifests; never accept arbitrary shell commands."""
import re
from pathlib import PurePosixPath


def validate_deployment(value, outputs):
    if value is None:return None
    required={'framework','entry','port','health_path','data_directory'}
    if not isinstance(value,dict) or set(value)!=required:
        raise ValueError('deployment requires framework, entry, port, health_path, data_directory')
    if value['framework'] not in {'flask','python_http','static'}:raise ValueError('Unsupported deployment framework')
    entry=value['entry']
    if not isinstance(entry,str) or entry not in outputs or entry.startswith('/') or '..' in PurePosixPath(entry).parts:
        raise ValueError('Deployment entry must be a declared output')
    if not entry.endswith('.html' if value['framework']=='static' else '.py'):raise ValueError('Deployment entry extension mismatch')
    if type(value['port']) is not int or not 1024<=value['port']<=65535:raise ValueError('Invalid container port')
    health=value['health_path']
    if not isinstance(health,str) or not re.fullmatch(r'/[A-Za-z0-9_./?=&%-]*',health) or health.startswith('//') or '..' in health:
        raise ValueError('Health check must be a local absolute URL path')
    data=value['data_directory']
    if not isinstance(data,str) or not re.fullmatch(r'/data(?:/[A-Za-z0-9_-]+)*',data):raise ValueError('Data directory must remain inside /data')
    return dict(value)
