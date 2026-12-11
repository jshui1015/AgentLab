"""Repeatable offline browser checks, with a closed declarative action schema."""
import json
import subprocess
import tempfile
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlsplit

from src.application.deployments import _bootstrap
from src.evaluation.feature_entries import validate_feature_entries

IMAGE='agentlab-browser-acceptance:1.64.1'
ACTIONS={'submit_fixture','fill','click','select','check','assert_text','assert_count','assert_attribute','capture','assert_changed','assert_visible','assert_value','assert_path','accept_dialog','reload','api_request','assert_number','assert_api_match','assert_api_value'}


def _validate_plan(plan):
    if not isinstance(plan,dict) or set(plan)-{'path','steps'}:raise ValueError('Invalid browser plan')
    path=plan.get('path','/')
    if not isinstance(path,str) or not path.startswith('/') or path.startswith('//') or '://' in path:raise ValueError('Browser path must remain local')
    steps=plan.get('steps')
    if not isinstance(steps,list) or not 1<=len(steps)<=80:raise ValueError('Expected 1..80 browser steps')
    for step in steps:
        if not isinstance(step,dict):raise ValueError('Step must be an object')
        extra=set(step)-{'action','selector','value','attribute','name','mode','url','method','body','status','store','field','scale','ui_effect','calculation','numeric_suffix'}
        if extra:raise ValueError('Unknown step fields '+str(sorted(extra))+'; use status, not expected_status')
        if step.get('action') not in ACTIONS:raise ValueError('Unsupported browser action '+repr(step.get('action'))+'; use click on actual links for navigation, not goto')
        if not isinstance(step.get('selector'),str) or len(step['selector'])>500:raise ValueError('Expected a bounded selector')
        if step.get('mode','text') not in {'text','screenshot'}:raise ValueError('Unsupported capture mode')
        action=step['action']
        if 'numeric_suffix' in step and (action!='assert_number' or not isinstance(step['numeric_suffix'],str) or not 1<=len(step['numeric_suffix'])<=100 or any(c.isdigit() for c in step['numeric_suffix'])):raise ValueError('numeric_suffix must be bounded literal metric text on assert_number')
        if 'ui_effect' in step and (action!='api_request' or step['ui_effect'] not in {'fixture','live_update'}):
            raise ValueError('ui_effect is fixture or live_update on api_request only')
        if action in {'fill','select','assert_text','assert_attribute','assert_value','assert_path'} and not isinstance(step.get('value'),str):raise ValueError('Expected literal action value')
        if action in {'api_request','assert_api_match','assert_api_value'}:
            url=step.get('url')
            if not isinstance(url,str) or not url.startswith('/') or url.startswith('//') or '\\' in url or '://' in url:raise ValueError('API checks must remain on the local application origin')
            if step.get('method','GET') not in {'GET','POST','PUT','PATCH','DELETE'}:raise ValueError('Unsupported API method')
            if type(step.get('status',200)) is not int or not 100<=step.get('status',200)<=599:raise ValueError('Expected HTTP status')
            if len(json.dumps(step.get('body',{})))>65536:raise ValueError('API fixture body is too large')
            if 'store' in step and (not isinstance(step['store'],str) or not step['store'].isidentifier()):raise ValueError('API response store must be named')
        if action in {'assert_number','assert_api_match','assert_api_value'}:
            import math
            if type(step.get('value')) not in {int,float} or not math.isfinite(step['value']):raise ValueError('Expected an independent finite numeric value')
            if type(step.get('scale',1)) not in {int,float} or not math.isfinite(step.get('scale',1)):raise ValueError('Expected numeric display scale')
        if action in {'assert_api_match','assert_api_value'} and (not isinstance(step.get('field'),str) or not step['field'] or len(step['field'])>200):raise ValueError('Expected JSON field path')
        from src.evaluation.browser_oracles import validate_calculation
        validate_calculation(step)
        if action=='assert_path'  and (not step['value'].startswith('/') or step['value'].startswith('//')):raise ValueError('Expected a local URL path')
        if action=='assert_count' and (type(step.get('value')) is not int or step['value']<0):raise ValueError('Expected element count')
        if action in {'capture','assert_changed'} and not isinstance(step.get('name'),str):raise ValueError('Capture must be named')
        if action=='assert_attribute' and not isinstance(step.get('attribute'),str):raise ValueError('Expected attribute name')
    return plan


def validate_plan(plan):
    """Report all malformed step fields together, without executing any action."""
    if not isinstance(plan,dict) or not isinstance(plan.get('steps'),list) or not 1<=len(plan['steps'])<=80:
        return _validate_plan(plan)
    errors=[]
    for i,step in enumerate(plan['steps'],1):
        try:_validate_plan({k:v for k,v in plan.items() if k!='steps'}|{'steps':[step]})
        except (ValueError,TypeError) as exc:errors.append('steps['+str(i-1)+']: '+str(exc))
        if isinstance(step,dict):
            if not isinstance(step.get('selector'),str):errors.append('steps['+str(i-1)+'].selector is required (use body for api_request)')
            if step.get('action') in {'assert_number','assert_api_match','assert_api_value'} and type(step.get('value')) not in {int,float}:errors.append('steps['+str(i-1)+'].value must be a JSON number, not formatted text')
    if errors:raise ValueError('; '.join(dict.fromkeys(errors)))
    return _validate_plan(plan)


def _run_worker(config,*,contents=None,bootstrap=None,network='none',image=IMAGE):
    with tempfile.TemporaryDirectory(prefix='agentlab-browser-') as folder:
        root=Path(folder);config_dir=root/'config';config_dir.mkdir()
        (config_dir/'plan.json').write_text(json.dumps(config),encoding='utf-8')
        (config_dir/'worker.py').write_text(Path(__file__).with_name('browser_worker.py').read_text(encoding='utf-8'),encoding='utf-8')
        container='agentlab-browser-'+uuid4().hex
        command=['docker','run','--rm','--name',container,'--init',
            '--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--memory','2g','--cpus','2','--pids-limit','256','--tmpfs','/tmp:rw,nosuid,size=512m',
            '--tmpfs','/data:rw,nosuid,size=128m','--mount',
            'type=bind,src='+str(config_dir)+',dst=/config,readonly']
        if contents is not None:
            source=root/'source';source.mkdir()
            for name,text in contents.items():
                path=source/name
                if not path.resolve().is_relative_to(source.resolve()):raise ValueError('Browser artifact escaped snapshot')
                path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8')
            (config_dir/'bootstrap.py').write_text(bootstrap,encoding='utf-8')
            command.extend(['--network',network,'--mount','type=bind,src='+str(source)+',dst=/source,readonly'])
        else:
            command.extend(['--network',network])
            if network=='bridge':
                command.extend(['--add-host','host.docker.internal:host-gateway'])
        try:
            inspected=subprocess.run(['docker','image','inspect','--format','{{.Id}}',image],capture_output=True,text=True,timeout=10)
            if inspected.returncode:return {'success':False,'unverified':True,'infrastructure_error':True,'error':'Build the pinned browser acceptance image first'}
            command.extend(['--entrypoint','python',inspected.stdout.strip(),'/config/worker.py'])
            completed=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=100)
            try:result=json.loads(completed.stdout)
            except ValueError:result={'success':False,'error':(completed.stderr or completed.stdout)[-1500:]}
            return result|{'image':inspected.stdout.strip(),'network':network,
                           'infrastructure_error':result.get('infrastructure_error',False) or completed.returncode in (125,126,127)}
        except (OSError,subprocess.SubprocessError) as exc:
            try:subprocess.run(['docker','rm','-f',container],capture_output=True,timeout=10)
            except (OSError,subprocess.SubprocessError):pass
            return {'success':False,'unverified':True,'infrastructure_error':True,'error':str(exc)}


def check_browser(contents,plan,*,kind='static',entry='index.html',feature_entries=(),image=IMAGE):
    validate_plan(plan)
    if kind not in {'static','flask','python_http'} or entry not in contents:raise ValueError('Browser entry must be an artifact with a supported adapter')
    entries=validate_feature_entries(list(feature_entries))
    return _run_worker({**plan,'feature_entries':entries,'start_app':True},
                       contents=contents,bootstrap=_bootstrap(kind,entry),image=image)


def check_deployed_entries(base_url,feature_entries,*,image=IMAGE):
    entries=validate_feature_entries(list(feature_entries))
    parsed=urlsplit(base_url)
    if (parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or parsed.username or parsed.password
            or not parsed.port or parsed.query or parsed.fragment or parsed.path not in {'','/'}):
        raise ValueError('Deployed browser checks require the runtime loopback URL')
    if not entries:
        return {'success':True,'features':[]}
    config={'base_url':base_url.rstrip('/'),
            'proxy_target':f'http://host.docker.internal:{parsed.port}',
            'path':'/','steps':[],
            'feature_entries':entries,'start_app':False}
    return _run_worker(config,network='bridge',image=image)
