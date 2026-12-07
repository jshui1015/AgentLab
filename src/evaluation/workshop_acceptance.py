"""Fixed external workshop acceptance inside an offline, read-only Docker snapshot."""
import json
import tempfile
from pathlib import Path
from src.sandbox.runner import DockerRunner


def check_workshop(contents,runner=None):
    root=Path(__file__).resolve().parents[2]
    steps=json.loads((Path(__file__).with_name('profiles')/'workshop_standard_http.json').read_text(encoding='utf-8'))['steps']
    harness = r"""
import os,sys,subprocess,tempfile,time,json,urllib.request
from acceptance_http import run_checks
with tempfile.TemporaryDirectory() as data:
    env=dict(os.environ,WORKSHOP_DB=data+'/records.db',WORKSHOP_PORT='8099',PORT='8099',NO_PROXY='127.0.0.1,localhost')
    process=None
    def launch():
        global process
        process=subprocess.Popen([sys.executable,'-B','app.py'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        url='http://127.0.0.1:8099/'
        for _ in range(60):
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url,timeout=.3) as response:
                    if response.status==200:return url
            except OSError:time.sleep(.1)
        raise RuntimeError('Application did not start for fixed external acceptance')
    def restart():
        process.terminate();process.wait(timeout=5)
        return launch()
    try:
        result=run_checks(launch(),STEPS,restart)
        print(json.dumps(result))
        sys.exit(0 if result['success'] else 1)
    finally:
        if process and process.poll() is None:process.terminate();process.wait(timeout=5)
"""
    harness=harness.replace('STEPS',repr(steps))
    with tempfile.TemporaryDirectory(prefix='agentlab-external-qa-') as folder:
        work=Path(folder)
        for name,text in contents.items():
            target=work/name
            if not target.resolve().is_relative_to(work.resolve()):raise ValueError('Acceptance input path escaped snapshot')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(text,encoding='utf-8')
        (work/'acceptance_http.py').write_text(Path(__file__).with_name('http_acceptance.py').read_text(encoding='utf-8'),encoding='utf-8')
        (work/'external_workshop_check.py').write_text(harness,encoding='utf-8')
        result=(runner or DockerRunner(timeout=45)).run_python(work,'external_workshop_check.py')
        try:checks=json.loads(result.output)
        except ValueError:checks={'success':False,'error':result.error or result.output,'unverified':True}
        return {'success':result.success and checks.get('success') is True,'checks':checks,
                'feedback':result.output or result.error,'infrastructure_error':not bool(result.output)}
