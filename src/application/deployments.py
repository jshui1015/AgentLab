"""Local Docker application delivery, separate from Graph acceptance."""
import ast
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from src.evaluation.validation_summary import deployable

_lock = threading.RLock()
_schedule_lock = threading.Lock()
_inflight = set()
ADAPTER_VERSION = 7
_status_cache = OrderedDict()
_status_lock = threading.RLock()
STATUS_TTL = 15.0
MAX_STATUS_CACHE = 256


def _docker(*args, timeout=30):
    result = subprocess.run(['docker', *args], capture_output=True, text=True,
                            timeout=timeout, shell=False)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout or 'Docker failed').strip()[-2000:])
    return result.stdout.strip()


def _location(run_id, *, create=True):
    from src.application import runs
    root = runs.get_run_workspace(run_id)
    if root.is_symlink():
        raise ValueError('Deployment workspace cannot be a symlink.')
    directory = root / '.deployment'
    if directory.is_symlink():
        raise ValueError('Deployment directory cannot be a symlink.')
    if create:
        directory.mkdir(exist_ok=True)
    return root, directory


def _save(directory, state):
    path = directory / 'state.json'
    if path.is_symlink():
        raise ValueError('Invalid deployment state path.')
    temporary = directory / 'state.tmp'
    if temporary.is_symlink():
        raise ValueError('Invalid deployment state path.')
    temporary.write_text(json.dumps(state, indent=2), encoding='utf-8')
    temporary.replace(path)
    return state


def status(run_id, *, force=False, inspect_container=True):
    if not run_id:
        return {'status': 'NOT_DEPLOYED'}
    _, directory = _location(run_id, create=False)
    path = directory / 'state.json'
    if path.is_symlink():
        raise ValueError('Invalid deployment state path.')
    if not path.exists():
        return {'status': 'NOT_DEPLOYED'}
    signature = (path.stat().st_mtime_ns, path.stat().st_size)
    key = str(path)
    with _status_lock:
        cached = _status_cache.get(key)
        if cached and cached[0] == signature and not force:
            if not inspect_container or time.monotonic() < cached[1]:
                _status_cache.move_to_end(key)
                return deepcopy(cached[2])
        state = json.loads(path.read_text(encoding='utf-8'))
        # Chat history rendering is passive: it never starts Docker processes.
        if not inspect_container:
            return state
        if state.get('status') == 'RUNNING':
            try:
                if _docker('inspect', '--format', '{{.State.Running}}', state['container'], timeout=3) != 'true':
                    state.update(status='STOPPED', url=None)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                state.update(status='UNAVAILABLE', url=None, error=str(exc))
        _status_cache[key] = (signature, time.monotonic() + STATUS_TTL, deepcopy(state))
        _status_cache.move_to_end(key)
        while len(_status_cache) > MAX_STATUS_CACHE:
            _status_cache.popitem(last=False)
        return state


def _application(root, files):
    files = tuple(files)
    contents = {
        name: (root / name).read_text(encoding='utf-8-sig')
        for name in files if Path(name).suffix == '.py'
        and '/' not in name and not name.startswith(('test_', 'check_', '_'))
    }
    for name in files:
        if Path(name).name=='index.html':
            contents[name]=(root/name).read_text(encoding='utf-8-sig')
    return _application_from_contents(contents)


def _application_from_contents(contents):
    candidates = sorted((name for name in contents if Path(name).suffix == '.py'
                         and '/' not in name and not name.startswith(('test_', 'check_', '_'))),
                        key=lambda name: (name not in ('app.py', 'main.py', 'server.py'), name))
    for name in candidates:
        tree = ast.parse(contents[name])
        if any((isinstance(n, ast.ImportFrom) and n.module == 'flask')
               or (isinstance(n, ast.Import) and any(a.name == 'flask' for a in n.names))
               for n in ast.walk(tree)):
            return 'flask', name
        if any((isinstance(n, ast.ImportFrom) and n.module == 'http.server'
                and any(a.name in ('HTTPServer', 'ThreadingHTTPServer') for a in n.names))
               or (isinstance(n, ast.Import) and any(a.name == 'http.server' for a in n.names))
               for n in ast.walk(tree)):
            return 'python_http', name
    indexes=[name for name in contents if Path(name).name=='index.html' and not Path(name).is_absolute() and '..' not in Path(name).parts]
    selected='index.html' if 'index.html' in indexes else indexes[0] if len(indexes)==1 else None
    if selected:
        text=contents[selected]
        if '{%' not in text and '{{' not in text:
            return 'static',selected
    return None, None


def _entry(root, files):
    return _application(root, files)[0]


def _bootstrap(kind, entry):
    setup = ("import shutil,os,sys; shutil.copytree('/source','/data/app',dirs_exist_ok=True); "
             "os.chdir('/data/app'); sys.path.insert(0,os.getcwd()); "
             "os.environ['HOST']='0.0.0.0'; os.environ['PORT']='8080'; "
             "os.makedirs('/data/tmp',exist_ok=True);os.environ['TMPDIR']='/data/tmp';os.environ['TEMP']='/data/tmp';os.environ['TMP']='/data/tmp';import tempfile;tempfile.tempdir='/data/tmp'; ")
    if kind == 'flask':
        return setup + ("import ast,runpy,inspect; from flask import Flask\n"
            "original_run=Flask.run\n"
            "started=False\n"
            "def serve(self,*args,**kwargs):\n"
            "    global started\n"
            "    started=True\n"
            "    return original_run(self,host='0.0.0.0',port=8080,debug=False,use_reloader=False,threaded=True)\n"
            "Flask.run=serve\n"
            "entry=" + repr(entry) + "\n"
            "tree=ast.parse(open(entry,encoding='utf-8-sig').read())\n"
            "factory=any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=='create_app' for n in tree.body)\n"
            "ns=runpy.run_path(entry,run_name='__agentlab_app__' if factory else '__main__')\n"
            "if not started:\n"
            "    built=any(isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='create_app' and any(isinstance(t,ast.Name) and t.id=='app' for t in n.targets) for n in tree.body)\n"
            "    app=ns.get('app') if built or not factory else ns['create_app']()\n"
            "    if not isinstance(app,Flask):raise RuntimeError('Deployment requires a Flask app or a no-argument create_app factory')\n"
            "    serve(app)\n")
    if kind == 'python_http':
        # Standard-library servers commonly bind to localhost or a hard-coded
        # port in main(). Adapt only HTTPServer inside the isolated app process.
        return setup + ("import http.server,runpy\n"
            "original_get_request=http.server.HTTPServer.get_request\n"
            "def bounded_get_request(self):\n"
            "    connection,address=original_get_request(self)\n"
            "    connection.settimeout(2)\n"
            "    return connection,address\n"
            "http.server.HTTPServer.get_request=bounded_get_request\n"
            "original_init=http.server.HTTPServer.__init__\n"
            "def local_init(self,address,handler,*args,**kwargs):\n"
            "    return original_init(self,('0.0.0.0',8080),handler,*args,**kwargs)\n"
            "http.server.HTTPServer.__init__=local_init\n"
            "runpy.run_path(" + repr(entry) + ",run_name='__main__')")
    return setup + ("import http.server\n"
        "class LandingHandler(http.server.SimpleHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        if self.path=='/' and " + repr(entry) + "!='index.html':\n"
        "            self.send_response(302);self.send_header('Location','/" + entry + "');self.end_headers();return\n"
        "        super().do_GET()\n"
        "http.server.ThreadingHTTPServer(('0.0.0.0',8080),LandingHandler).serve_forever()")


def automatic(run_id):
    """Start verified legacy deliveries once on viewing, without blocking UI polls."""
    from src.application import runs
    if not run_id:
        return {'status': 'NOT_DEPLOYED'}
    current = status(run_id)
    if os.environ.get('AGENTLAB_AUTO_DEPLOY', '1') == '0':
        return current
    eligible = current['status'] in {'NOT_DEPLOYED', 'STARTING'} or (
        current['status'] == 'NOT_APPLICABLE' and current.get('adapter_version', 0) < ADAPTER_VERSION)
    if not eligible:return current
    try:snapshot=runs.get_run_status(run_id)
    except runs.RunPreparing:return {'status':'PREPARING'}
    if not deployable(snapshot):return current
    with _schedule_lock:
        if run_id not in _inflight:
            _, directory = _location(run_id)
            _save(directory, dict(current, status='STARTING', adapter_version=ADAPTER_VERSION))
            _inflight.add(run_id)
            def launch():
                try:
                    start(run_id)
                except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as exc:
                    _, directory = _location(run_id)
                    _save(directory, {'status': 'FAILED', 'error': str(exc), 'adapter_version': ADAPTER_VERSION})
                finally:
                    with _schedule_lock:
                        _inflight.discard(run_id)
            threading.Thread(target=launch, name='agentlab-deploy-'+run_id, daemon=True).start()
    return {'status': 'STARTING'}


def start(run_id):
    from src.application import runs
    with _lock:
        root, directory = _location(run_id)
        saved = runs.read_run_checkpoint(run_id)
        snapshot_status = runs.get_run_status(run_id)
        if not deployable(snapshot_status):
            raise ValueError('Only verified successful runs can be deployed.')
        files = saved['metadata']['task']['output_files']
        from src.evaluation.feature_entries import requires_feature_entries, validate_feature_entries
        task_record=saved['metadata']['task']
        feature_entries=validate_feature_entries(task_record.get('feature_entries'),files)
        if (task_record.get('feature_entries') is not None
                and requires_feature_entries(task_record.get('goal',''),files) and not feature_entries):
            raise ValueError('Web application delivery is missing its feature_entries contract.')
        manifest = []
        for name in files:
            path = root / name
            if Path(name).is_absolute() or '..' in Path(name).parts or path.resolve() != path or not path.is_file():
                raise ValueError('Invalid published deployment file: ' + name)
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
            fingerprints = snapshot_status.get("output_sha256")
            if fingerprints is not None and fingerprints.get(name) != checksum:
                raise ValueError("Output no longer matches the completed run: " + name)
            manifest.append((name, checksum))
        from src.application.deployment_contract import validate_deployment
        contract = validate_deployment(saved['metadata'].get('deployment'), files)
        kind, entry = (contract['framework'], contract['entry']) if contract else _application(root, files)
        port = contract['port'] if contract else 8080
        health_path = contract['health_path'] if contract else '/'
        data_directory = contract['data_directory'] if contract else '/data'

        if not kind:
            return _save(directory, {'status': 'NOT_APPLICABLE', 'error': 'No supported web application was found in the verified delivery (Flask, Python HTTPServer or standalone index.html).', 'adapter_version': ADAPTER_VERSION})
        image = os.environ.get('AGENTLAB_DEPLOY_IMAGE') or saved['metadata'].get('python_image', 'python:3.13-slim')
        digest = hashlib.sha256(json.dumps(
            [manifest, image, ADAPTER_VERSION, kind, entry, contract, feature_entries],
            ensure_ascii=False).encode()).hexdigest()
        current = status(run_id, force=True)
        if current.get('digest') == digest and current.get('status') == 'RUNNING':
            return current
        container = 'agentlab-app-' + hashlib.sha256((run_id + digest).encode()).hexdigest()[:24]
        state = {'status': 'STARTING', 'container': container, 'digest': digest, 'kind': kind, 'entry': entry, 'image': image, 'adapter_version': ADAPTER_VERSION, 'contract': contract, 'port': port, 'health_path': health_path, 'data_directory': data_directory,
                 'feature_entries':feature_entries}
        _save(directory, state)
        upgrade = None
        try:
            image_id = _docker('image', 'inspect', '--format', '{{.Id}}', image)
            if kind == 'flask':
                _docker('run', '--rm', '--network', 'none', '--entrypoint', 'python', image_id,
                        '-c', 'import flask')
            snapshot = directory / digest
            if snapshot.exists():
                # Reuse only byte-identical frozen files; never trust application-modified data.
                for name, checksum in manifest:
                    path = snapshot / name
                    if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
                        raise ValueError('Deployment snapshot changed; manual inspection required.')
            else:
                snapshot.mkdir()
                for name, _ in manifest:
                    destination = snapshot / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(root / name, destination)
            from src.application.app_upgrades import prepare as prepare_upgrade
            same_candidate=current.get('container')==container and current.get('digest')==digest
            try:
                candidate_running=_docker('inspect','--format','{{.State.Running}}',container)=='true'
                if _docker('inspect','--format','{{index .Config.Labels "agentlab.run"}}',container)!=run_id:
                    raise ValueError('Candidate container ownership mismatch')
            except ValueError as inspection_error:
                if 'ownership mismatch' in str(inspection_error):raise
                candidate_running=False
            initialized=same_candidate and (current.get('initialized') or current.get('status')=='STOPPED')
            if same_candidate and candidate_running:
                upgrade=current.get('upgrade') if (current.get('upgrade') or {}).get('status')=='CANDIDATE_TESTING' else None
                state['upgrade']=current.get('upgrade')
            elif initialized:
                state['upgrade']=current.get('upgrade')
            else:
                upgrade=prepare_upgrade(saved,run_id,container,image_id,_docker,
                    journal=lambda progress:_save(directory,dict(state,upgrade=progress)),resume_record=current.get('upgrade'))
                state['upgrade']=upgrade
            # Docker owns persistent data; no writable host directory or Docker socket is exposed.
            volume = container + '-data'
            state['volume']=volume
            bootstrap = _bootstrap(kind, entry).replace('8080', str(port))
            bootstrap = 'import os;os.makedirs(' + repr(data_directory) + ',exist_ok=True);os.environ["AGENTLAB_DATA_DIR"]=' + repr(data_directory) + ';' + bootstrap
            # Recover an existing instance after a process interruption rather than duplicating it.
            try:
                _docker('inspect', container)
            except ValueError:
                _docker('run', '-d', '--name', container, '--label', 'agentlab.run='+run_id,
                        '--memory', '512m', '--cpus', '1', '--pids-limit', '96', '--read-only',
                        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                        '--tmpfs', '/tmp:rw,nosuid,size=64m', '-p', f'127.0.0.1::{port}',
                        '--mount', f'type=bind,src={snapshot},dst=/source,readonly',
                        '--mount', f'type=volume,src={volume},dst=/data',
                        '--entrypoint', 'python', image_id, '-c', bootstrap)
            else:
                _docker('start', container)
            address = _docker('port', container, str(port)+'/tcp').splitlines()[0]
            if not address.startswith('127.0.0.1:') or not address.split(':')[-1].isdigit():
                raise ValueError('Docker did not return a loopback port.')
            url = 'http://' + address + '/'
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
            for _ in range(30):
                try:
                    with opener.open(url.rstrip('/')+health_path, timeout=1) as response:
                        if response.status < 400:
                            break
                except OSError:
                    time.sleep(.25)
            else:
                raise ValueError('Application health check failed. ' + _docker('logs', '--tail', '20', container))
            if feature_entries:
                from src.evaluation.browser_acceptance import check_deployed_entries
                entry_verification=check_deployed_entries(url,feature_entries)
                state['entry_verification']=entry_verification
                if not entry_verification.get('success'):
                    reason=json.dumps(entry_verification,ensure_ascii=False)
                    failed_paths={item.get('path') for item in entry_verification.get('features',())
                                  if not item.get('passed')}
                    owners=sorted({path for item in feature_entries if item['path'] in failed_paths
                                   for path in item.get('implementation_files',())})
                    if not owners and not entry_verification.get('infrastructure_error'):
                        owners=[entry]
                    state['rework_record']={
                        'stage':'deployed_browser_acceptance',
                        'status':'PENDING_REWORK' if not entry_verification.get('infrastructure_error') else 'UNVERIFIED_INFRASTRUCTURE',
                        'feature_entries':sorted(path for path in failed_paths if path),
                        'owner_files':owners,
                        'reason':reason,
                    }
                    if upgrade:
                        from src.application.app_upgrades import finish as finish_upgrade
                        try:state['upgrade']=finish_upgrade(upgrade,False,_docker)
                        except (ValueError,OSError,subprocess.SubprocessError) as recovery_error:
                            state['rework_record']['recovery_error']=str(recovery_error)
                    try:
                        _docker('stop',container,timeout=10)
                    except (ValueError,OSError,subprocess.SubprocessError) as stop_error:
                        state['rework_record']['cleanup_error']=str(stop_error)
                    return _save(directory,dict(state,status='FAILED',
                        error='Deployed feature-entry browser acceptance failed: '+reason,url=None))
            if upgrade:
                from src.application.app_upgrades import finish as finish_upgrade, verify_candidate_data
                upgrade = verify_candidate_data(upgrade, run_id, image_id, _docker)
                state['upgrade']=finish_upgrade(upgrade,True,_docker)
            return _save(directory, dict(state, status='RUNNING', url=url, initialized=True))
        except (ValueError, OSError, SyntaxError, subprocess.SubprocessError) as exc:
            try:
                _docker('stop', container, timeout=10)
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
            if upgrade:
                from src.application.app_upgrades import finish as finish_upgrade
                try:state['upgrade']=finish_upgrade(upgrade,False,_docker)
                except (ValueError,OSError,subprocess.SubprocessError) as recovery_error:
                    state['upgrade']=dict(upgrade,status='RECOVERY_REQUIRED',error=str(recovery_error))
            return _save(directory, dict(state, status='FAILED', error=str(exc), url=None))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def stop(run_id):
    with _lock:
        _, directory = _location(run_id)
        state = status(run_id, force=True)
        if state.get('container'):
            labels = _docker('inspect', '--format', '{{index .Config.Labels "agentlab.run"}}', state['container'])
            if labels != run_id:
                raise ValueError('Container ownership mismatch.')
            _docker('stop', state['container'])
        return _save(directory, dict(state, status='STOPPED', url=None))


def restart(run_id):
    with _lock:
        stop(run_id)
        return start(run_id)
