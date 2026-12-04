"""Local Docker application delivery, separate from Graph acceptance."""
import ast
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

_lock = threading.RLock()
_schedule_lock = threading.Lock()
_inflight = set()
ADAPTER_VERSION = 2


def _docker(*args, timeout=30):
    result = subprocess.run(['docker', *args], capture_output=True, text=True,
                            timeout=timeout, shell=False)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout or 'Docker failed').strip()[-2000:])
    return result.stdout.strip()


def _location(run_id):
    from src.application import runs
    root = runs.get_run_workspace(run_id)
    if root.is_symlink():
        raise ValueError('Deployment workspace cannot be a symlink.')
    directory = root / '.deployment'
    if directory.is_symlink():
        raise ValueError('Deployment directory cannot be a symlink.')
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


def status(run_id):
    if not run_id:
        return {'status': 'NOT_DEPLOYED'}
    _, directory = _location(run_id)
    path = directory / 'state.json'
    if path.is_symlink():
        raise ValueError('Invalid deployment state path.')
    state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'status': 'NOT_DEPLOYED'}
    if state.get('status') == 'RUNNING':
        try:
            if _docker('inspect', '--format', '{{.State.Running}}', state['container']) != 'true':
                state.update(status='STOPPED', url=None)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            state.update(status='UNAVAILABLE', url=None, error=str(exc))
    return state


def _application(root, files):
    candidates = sorted((name for name in files if Path(name).suffix == '.py'
                         and '/' not in name and not name.startswith(('test_', 'check_', '_'))),
                        key=lambda name: (name not in ('app.py', 'main.py', 'server.py'), name))
    for name in candidates:
        tree = ast.parse((root / name).read_text(encoding='utf-8-sig'))
        if any((isinstance(n, ast.ImportFrom) and n.module == 'flask')
               or (isinstance(n, ast.Import) and any(a.name == 'flask' for a in n.names))
               for n in ast.walk(tree)):
            return 'flask', name
        if any((isinstance(n, ast.ImportFrom) and n.module == 'http.server'
                and any(a.name in ('HTTPServer', 'ThreadingHTTPServer') for a in n.names))
               or (isinstance(n, ast.Import) and any(a.name == 'http.server' for a in n.names))
               for n in ast.walk(tree)):
            return 'python_http', name
    if 'index.html' in files:
        text = (root / 'index.html').read_text(encoding='utf-8-sig')
        if '{%' not in text and '{{' not in text:
            return 'static', 'index.html'
    return None, None


def _entry(root, files):
    return _application(root, files)[0]


def _bootstrap(kind, entry):
    setup = ("import shutil,os,sys; shutil.copytree('/source','/data/app',dirs_exist_ok=True); "
             "os.chdir('/data/app'); sys.path.insert(0,os.getcwd()); "
             "os.environ['HOST']='0.0.0.0'; os.environ['PORT']='8080'; ")
    if kind == 'flask':
        return setup + ("import runpy; ns=runpy.run_path(" + repr(entry) + "); "
                        "ns['app'].run(host='0.0.0.0',port=8080,debug=False,use_reloader=False)")
    if kind == 'python_http':
        # Standard-library servers commonly bind to localhost or a hard-coded
        # port in main(). Adapt only HTTPServer inside the isolated app process.
        return setup + ("import http.server,runpy\n"
            "original_init=http.server.HTTPServer.__init__\n"
            "def local_init(self,address,handler,*args,**kwargs):\n"
            "    return original_init(self,('0.0.0.0',8080),handler,*args,**kwargs)\n"
            "http.server.HTTPServer.__init__=local_init\n"
            "runpy.run_path(" + repr(entry) + ",run_name='__main__')")
    return setup + "import http.server;http.server.HTTPServer(('0.0.0.0',8080),http.server.SimpleHTTPRequestHandler).serve_forever()"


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
    if not eligible or runs.get_run_status(run_id)['status'] != 'SUCCEEDED':
        return current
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
        if runs.get_run_status(run_id)['status'] != 'SUCCEEDED':
            raise ValueError('Only verified successful runs can be deployed.')
        files = saved['metadata']['task']['output_files']
        manifest = []
        for name in files:
            path = root / name
            if Path(name).is_absolute() or '..' in Path(name).parts or path.resolve() != path or not path.is_file():
                raise ValueError('Invalid published deployment file: ' + name)
            manifest.append((name, hashlib.sha256(path.read_bytes()).hexdigest()))
        kind, entry = _application(root, files)
        if not kind:
            return _save(directory, {'status': 'NOT_APPLICABLE', 'error': 'No supported web application was found in the verified delivery (Flask, Python HTTPServer or standalone index.html).', 'adapter_version': ADAPTER_VERSION})
        image = os.environ.get('AGENTLAB_DEPLOY_IMAGE') or saved['metadata'].get('python_image', 'python:3.13-slim')
        digest = hashlib.sha256(json.dumps([manifest, image, ADAPTER_VERSION, kind, entry]).encode()).hexdigest()
        current = status(run_id)
        if current.get('digest') == digest and current.get('status') == 'RUNNING':
            return current
        container = 'agentlab-app-' + hashlib.sha256((run_id + digest).encode()).hexdigest()[:24]
        state = {'status': 'STARTING', 'container': container, 'digest': digest, 'kind': kind, 'entry': entry, 'image': image, 'adapter_version': ADAPTER_VERSION}
        _save(directory, state)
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
            # Docker owns persistent data; no writable host directory or Docker socket is exposed.
            volume = container + '-data'
            bootstrap = _bootstrap(kind, entry)
            # Recover an existing instance after a process interruption rather than duplicating it.
            try:
                _docker('inspect', container)
            except ValueError:
                _docker('run', '-d', '--name', container, '--label', 'agentlab.run='+run_id,
                        '--memory', '512m', '--cpus', '1', '--pids-limit', '96', '--read-only',
                        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                        '--tmpfs', '/tmp:rw,nosuid,size=64m', '-p', '127.0.0.1::8080',
                        '--mount', f'type=bind,src={snapshot},dst=/source,readonly',
                        '--mount', f'type=volume,src={volume},dst=/data',
                        '--entrypoint', 'python', image_id, '-c', bootstrap)
            else:
                _docker('start', container)
            address = _docker('port', container, '8080/tcp').splitlines()[0]
            if not address.startswith('127.0.0.1:') or not address.split(':')[-1].isdigit():
                raise ValueError('Docker did not return a loopback port.')
            url = 'http://' + address + '/'
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
            for _ in range(30):
                try:
                    with opener.open(url, timeout=1) as response:
                        if response.status < 400:
                            break
                except OSError:
                    time.sleep(.25)
            else:
                raise ValueError('Application health check failed. ' + _docker('logs', '--tail', '20', container))
            return _save(directory, dict(state, status='RUNNING', url=url))
        except (ValueError, OSError, SyntaxError, subprocess.SubprocessError) as exc:
            try:
                _docker('stop', container, timeout=10)
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
            return _save(directory, dict(state, status='FAILED', error=str(exc), url=None))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def stop(run_id):
    with _lock:
        _, directory = _location(run_id)
        state = status(run_id)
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
