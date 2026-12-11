"""Copy-on-upgrade data volumes; never migrate by sharing a mutable old volume."""
import json
from pathlib import Path


def prepare(saved,new_run,new_container,image_id,docker,*,journal=None,resume_record=None):
    previous=(saved.get('metadata',{}).get('group_origin') or {}).get('previous_run_id') or saved.get('metadata',{}).get('conversation_parent')
    if not previous:return None
    from src.application import deployments,runs
    if previous==new_run:raise ValueError('Upgrade lineage cannot refer to itself')
    if runs.get_run_status(previous)['status']!='SUCCEEDED':raise ValueError('Upgrade source must be a verified run')
    state=deployments.status(previous,force=True)
    container=state.get('container')
    if not container:return None
    if docker('inspect','--format','{{index .Config.Labels "agentlab.run"}}',container)!=previous:raise ValueError('Upgrade source container ownership mismatch')
    old_volume=state.get('volume',container+'-data')
    if not old_volume.startswith('agentlab-app-'):raise ValueError('Unexpected upgrade volume')
    mounts=json.loads(docker('inspect','--format','{{json .Mounts}}',container))
    if not any(item.get('Type')=='volume' and item.get('Destination')=='/data' and item.get('Name')==old_volume for item in mounts):
        raise ValueError('Upgrade source data volume does not match its container')
    new_data=(saved.get('metadata',{}).get('deployment') or {}).get('data_directory','/data')
    if state.get('data_directory','/data')!=new_data:
        raise ValueError('Data-directory changes require an explicit migration; previous app kept running')
    record={'previous_run_id':previous,'previous_container':container,'previous_url':state.get('url'),
            'source_volume':old_volume,'target_volume':new_container+'-data','paused':False,'status':'COPYING'}
    try:
        if journal:journal(record)
        if state['status']=='RUNNING':
            paused=docker('inspect','--format','{{.State.Paused}}',container)=='true'
            if paused and not (resume_record and resume_record.get('previous_container')==container and resume_record.get('target_volume')==record['target_volume']):
                raise ValueError('Source app was already paused outside this upgrade; review required')
            if not paused:docker('pause',container)
            record['paused']=True
            if journal:journal(record)
        _,directory=deployments._location(previous,create=False)
        snapshot=directory/state['digest']
        import hashlib
        source_files={str(p.relative_to(snapshot).as_posix()):hashlib.sha256(p.read_bytes()).hexdigest() for p in snapshot.rglob('*') if p.is_file()}
        new_files=saved.get('metadata',{}).get('task',{}).get('output_files',[])
        script=("import shutil,pathlib,hashlib\n"
                "for p in pathlib.Path('/to').iterdir():\n"
                " p.unlink() if p.is_symlink() or p.is_file() else shutil.rmtree(p)\n"
                "shutil.copytree('/from','/to',dirs_exist_ok=True,symlinks=True);\n"
                "root=pathlib.Path('/to').resolve()\n"
                "for cache in root.rglob('__pycache__'):\n"
                " if cache.is_dir() and not cache.is_symlink():shutil.rmtree(cache)\n"
                "for name in "+repr(source_files)+":\n"
                " p=root/'app'/name\n"
                " if not p.resolve().is_relative_to(root):raise ValueError('Copied source path escaped data volume')\n"
                " if p.is_file():\n"
                "  changed=hashlib.sha256(p.read_bytes()).hexdigest()!="+repr(source_files)+"[name]\n"
                "  if changed and p.suffix.lower() not in {'.py','.html','.css','.js'}:\n"
                "   if name in "+repr(new_files)+":raise ValueError('Runtime data conflicts with published source: '+name)\n"
                "  else:p.unlink()\n")
        from uuid import uuid4
        helper='agentlab-upgrade-copy-'+uuid4().hex
        try:
            docker('run','--rm','--name',helper,'--label','agentlab.upgrade='+new_run,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
                   '--memory','256m','--cpus','1','--pids-limit','64','--mount','type=volume,src='+old_volume+',dst=/from,readonly',
                   '--mount','type=volume,src='+record['target_volume']+',dst=/to','--entrypoint','python',image_id,'-c',script)
        finally:
            try:docker('rm','-f',helper)
            except (ValueError,OSError):pass
        record['status']='CANDIDATE_TESTING'
        if journal:journal(record)
        return record
    except Exception:
        if record['paused']:docker('unpause',container)
        raise


def finish(record,success,docker):
    if not record:return None
    from src.application import deployments
    import json
    container=record['previous_container']
    if docker('inspect','--format','{{index .Config.Labels "agentlab.run"}}',container)!=record['previous_run_id']:
        raise ValueError('Rollback source ownership mismatch')
    _,directory=deployments._location(record['previous_run_id'],create=False)
    path=directory/'state.json'
    old=json.loads(path.read_text(encoding='utf-8'))
    if success:
        if record['paused'] and docker('inspect','--format','{{.State.Running}}',container)=='true':
            docker('kill',container)
        deployments._save(directory,dict(old,status='STOPPED',url=None,upgrade_successor_volume=record['target_volume']))
        return dict(record,status='ACTIVATED',paused=False)
    if record['paused'] or (old.get('entry_verification') or {}).get('success') is True:
        running=docker('inspect','--format','{{.State.Running}}',container)=='true'
        if not running:docker('start',container)
        elif docker('inspect','--format','{{.State.Paused}}',container)=='true':docker('unpause',container)
        address=docker('port',container,str(old.get('port',8080))+'/tcp').splitlines()[0]
        if not address.startswith('127.0.0.1:'):raise ValueError('Rollback did not expose a local port')
        record=dict(record,previous_url='http://'+address+'/')
        _check_restored_url(record['previous_url'],old.get('health_path','/'))
        deployments._save(directory,dict(old,status='RUNNING',url=record['previous_url']))
    if not record.get('previous_url'):return dict(record,status='PREVIOUS_VERSION_UNAVAILABLE',paused=False)
    return dict(record,status='ROLLED_BACK',paused=False)

def _check_restored_url(origin,path):
    import urllib.request,time
    from src.application.app_controls import _delivery_origin
    if not _delivery_origin(origin):raise ValueError('Invalid rollback origin')
    if not isinstance(path,str) or not path.startswith('/') or path.startswith('//'):raise ValueError('Invalid rollback health path')
    from src.application.deployments import _NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
    for _ in range(20):
        try:
            with opener.open(origin.rstrip('/')+path,timeout=1) as response:
                if response.status==200:return
        except OSError:pass
        time.sleep(.25)
    raise ValueError('Previous version did not pass its restored health check')

def recover_failed_upgrade(run_id):
    """Retry operational rollback; never rewrite a Graph verdict or source artifact."""
    from src.application import deployments
    state=deployments.status(run_id,force=True)
    if state.get('status')!='FAILED' or not state.get('upgrade'):raise ValueError('No failed upgrade to recover')
    recovered=finish(state['upgrade'],False,deployments._docker)
    _,directory=deployments._location(run_id,create=False)
    return deployments._save(directory,dict(state,upgrade=recovered))
