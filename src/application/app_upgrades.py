"""Copy-on-upgrade data volumes with SQLite snapshots, schema checks, and rollback business verification."""
import json
import sqlite3
from pathlib import Path


_SQLITE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3"})
_TRACEBACK_MARKERS = ("Traceback (most recent call last):", "Internal Server Error", "sqlite3.OperationalError")


def inspect_sqlite_snapshot(root_dir):
    """Inspect all SQLite databases under root_dir for schema, row counts, and PRAGMA integrity."""
    root = Path(root_dir)
    databases = {}
    if not root.is_dir():
        return {"databases": databases, "total_tables": 0, "total_rows": 0}
    total_tables = 0
    total_rows = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in _SQLITE_SUFFIXES:
            continue
        rel = path.relative_to(root).as_posix()
        conn = None
        try:
            conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
            integrity = conn.execute("PRAGMA integrity_check").fetchone()
            integrity_ok = bool(integrity and str(integrity[0]).lower() == "ok")
            tables = {}
            for (tname,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall():
                cols = [row[1] for row in conn.execute(f'PRAGMA table_info("{tname}")').fetchall()]
                count = int(conn.execute(f'SELECT COUNT(*) FROM "{tname}"').fetchone()[0])
                tables[tname] = {"columns": cols, "row_count": count}
                total_tables += 1
                total_rows += count
            databases[rel] = {"integrity_ok": integrity_ok, "tables": tables}
        except sqlite3.Error as exc:
            databases[rel] = {"integrity_ok": False, "error": str(exc), "tables": {}}
        finally:
            if conn is not None:
                conn.close()
    return {"databases": databases, "total_tables": total_tables, "total_rows": total_rows}


def compare_data_snapshots(before, after, *, allow_row_decrease=False):
    """Compare V1 vs V2 SQLite snapshots for integrity, schema compatibility, and row preservation."""
    issues = []
    before_dbs = (before or {}).get("databases") or {}
    after_dbs = (after or {}).get("databases") or {}
    for db_name, b_info in before_dbs.items():
        if db_name not in after_dbs:
            issues.append(f"Database missing after upgrade: {db_name}")
            continue
        a_info = after_dbs[db_name]
        if not a_info.get("integrity_ok"):
            issues.append(f"SQLite integrity check failed for {db_name}")
            continue
        b_tables = b_info.get("tables") or {}
        a_tables = a_info.get("tables") or {}
        for tname, b_tbl in b_tables.items():
            if tname not in a_tables:
                issues.append(f"Table '{tname}' missing in {db_name} after upgrade")
                continue
            a_tbl = a_tables[tname]
            missing_cols = [c for c in (b_tbl.get("columns") or ()) if c not in (a_tbl.get("columns") or ())]
            if missing_cols:
                issues.append(f"Table '{tname}' in {db_name} lost column(s): {', '.join(missing_cols)}")
            b_rows = int(b_tbl.get("row_count", 0))
            a_rows = int(a_tbl.get("row_count", 0))
            if not allow_row_decrease and a_rows < b_rows:
                issues.append(f"Table '{tname}' in {db_name} lost rows ({b_rows} -> {a_rows})")
    for db_name, a_info in after_dbs.items():
        if db_name not in before_dbs and not a_info.get("integrity_ok"):
            issues.append(f"New database failed integrity check: {db_name}")
    return {
        "compatible": not issues,
        "issues": issues,
        "summary": {
            "tables_before": (before or {}).get("total_tables", 0),
            "tables_after": (after or {}).get("total_tables", 0),
            "rows_before": (before or {}).get("total_rows", 0),
            "rows_after": (after or {}).get("total_rows", 0),
        },
    }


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
                "  else:p.unlink()\n"
                "import sqlite3,json as _json\n"
                "dbs={};tt=0;tr=0\n"
                "for p in sorted(root.rglob('*')):\n"
                " if p.is_file() and not p.is_symlink() and p.suffix.lower() in {'.db','.sqlite','.sqlite3'}:\n"
                "  rel=p.relative_to(root).as_posix()\n"
                "  try:\n"
                "   c=sqlite3.connect('file:'+p.as_posix()+'?mode=ro',uri=True,timeout=5)\n"
                "   ic=c.execute('PRAGMA integrity_check').fetchone()\n"
                "   ok=bool(ic and str(ic[0]).lower()=='ok');tbls={}\n"
                "   for (tn,) in c.execute(\"SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name\").fetchall():\n"
                "    cols=[r[1] for r in c.execute('PRAGMA table_info(\"'+tn+'\")').fetchall()]\n"
                "    cnt=int(c.execute('SELECT COUNT(*) FROM \"'+tn+'\"').fetchone()[0])\n"
                "    tbls[tn]={'columns':cols,'row_count':cnt};tt+=1;tr+=cnt\n"
                "   c.close();dbs[rel]={'integrity_ok':ok,'tables':tbls}\n"
                "  except Exception as e:\n"
                "   dbs[rel]={'integrity_ok':False,'error':str(e),'tables':{}}\n"
                "print('AGENTLAB_DATA_SNAPSHOT:'+_json.dumps({'databases':dbs,'total_tables':tt,'total_rows':tr},ensure_ascii=False))\n")
        from uuid import uuid4
        helper='agentlab-upgrade-copy-'+uuid4().hex
        try:
            copy_out = docker('run','--rm','--name',helper,'--label','agentlab.upgrade='+new_run,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
                   '--memory','256m','--cpus','1','--pids-limit','64','--mount','type=volume,src='+old_volume+',dst=/from,readonly',
                   '--mount','type=volume,src='+record['target_volume']+',dst=/to','--entrypoint','python',image_id,'-c',script)
            if isinstance(copy_out, str):
                for line in copy_out.splitlines():
                    if line.startswith('AGENTLAB_DATA_SNAPSHOT:'):
                        try:
                            record['data_snapshot_before'] = json.loads(line.split(':', 1)[1])
                        except ValueError:
                            pass
                        break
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
        rollback_verification = _verify_restored_app(record['previous_url'], old)
        record['rollback_verification'] = rollback_verification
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
                body = response.read(65536).decode('utf-8', errors='replace')
                if response.status==200 and body.strip() and not any(m in body for m in _TRACEBACK_MARKERS):
                    return body
        except OSError:pass
        time.sleep(.25)
    raise ValueError(f'Previous version did not pass restored business check on {path}')


def _verify_restored_app(origin, old_state):
    """Verify both health_path and all declared feature entries return clean business responses after rollback."""
    health_path = (old_state or {}).get('health_path', '/')
    _check_restored_url(origin, health_path)
    checked = [{'path': health_path, 'status': 'PASSED'}]
    failed = []
    seen = {health_path}
    for entry in (old_state or {}).get('feature_entries') or ():
        if not isinstance(entry, dict):
            continue
        epath = entry.get('path')
        if not isinstance(epath, str) or not epath.startswith('/') or epath in seen:
            continue
        seen.add(epath)
        try:
            body = _check_restored_url(origin, epath)
            visible = entry.get('visible_text')
            if isinstance(visible, str) and visible.strip() and visible.strip() not in body:
                raise ValueError(f"Expected text '{visible.strip()}' missing on restored route {epath}")
            checked.append({'path': epath, 'name': entry.get('name', epath), 'status': 'PASSED'})
        except ValueError as exc:
            failed.append({'path': epath, 'error': str(exc)})
    if failed:
        raise ValueError('Restored previous version failed feature regression: ' + '; '.join(f['error'] for f in failed))
    return {'passed': True, 'health_path': health_path, 'checked_entries': checked, 'failed_entries': failed}

def recover_failed_upgrade(run_id):
    """Retry operational rollback; never rewrite a Graph verdict or source artifact."""
    from src.application import deployments
    state=deployments.status(run_id,force=True)
    if state.get('status')!='FAILED' or not state.get('upgrade'):raise ValueError('No failed upgrade to recover')
    recovered=finish(state['upgrade'],False,deployments._docker)
    _,directory=deployments._location(run_id,create=False)
    return deployments._save(directory,dict(state,upgrade=recovered))
